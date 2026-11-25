from __future__ import annotations

import logging
from datetime import time
from pathlib import Path

import toml
from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.models.child import Employee, Location, Owner, Schedule, Service
from src.profile_loader import atomic_toml_write, merge_template_additive
from src.services.guidance import end_guidance, start_guidance
from src.services.onboarding import sync_config_to_db
from src.templates import list_templates, load_template

logger = logging.getLogger(__name__)


async def start_owner_wizard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data:
        return
    start_guidance(context, "owner", "wizard", "welcome")
    msg = update.message or update.effective_message
    if msg is None:
        logger.warning("start_owner_wizard: update nema poruku (update_id=%s)", update.update_id)
        return
    templates = list_templates()
    if templates:
        await msg.reply_text(
            "Dobrodošli! Želite li da učitate šablon delatnosti?\n"
            f"Dostupni: {', '.join(templates)}\n"
            "Pošaljite naziv šablona ili napišite *ne* za ručno podešavanje."
        )
        guidance = context.user_data.get("guidance")
        if guidance:
            guidance.step = "ask_template"
            guidance.data["templates"] = templates
        return
    await msg.reply_text(
        "Dobrodošli! Prvo da dodamo usluge koje nudite.\n"
        "Pošaljite uslugu u formatu: Ime Trajanje Cena\n"
        "Primer: Šišanje 30 800\n"
        "Kad završite, napišite *gotovo*."
    )
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.step = "add_service"
        guidance.data["services"] = []


async def handle_wizard_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data:
        return False
    session = context.user_data.get("guidance")
    if not session or not session.active or session.flow != "wizard":
        return False
    if not update.message or not update.message.text:
        return False
    text = update.message.text.strip().lower()

    if text == "gotovo" or text == "/gotovo":
        return await _wizard_next_step(update, context)

    step = session.step
    if step == "ask_template":
        return await _wizard_apply_template(update, context)
    if step == "add_service":
        return await _wizard_add_service(update, context)
    elif step == "ask_employees":
        return await _wizard_ask_employees(update, context)
    elif step == "add_employee":
        return await _wizard_add_employee(update, context)
    elif step == "set_hours":
        return await _wizard_set_hours(update, context)
    elif step == "ask_locations":
        return await _wizard_ask_locations(update, context)
    elif step == "add_location":
        return await _wizard_add_location(update, context)
    return False


async def _wizard_add_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    parts = text.rsplit(" ", 2)
    if len(parts) != 3:
        await update.message.reply_text(
            "Neispravan format. Koristite: Ime Trajanje Cena\nPrimer: Šišanje 30 800"
        )
        return True
    name, dur_str, price_str = parts
    if not dur_str.isdigit() or not price_str.replace(".", "", 1).isdigit():
        await update.message.reply_text("Trajanje mora biti broj (minuti), cena broj.")
        return True
    from src.services.currency import convert_to_base

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    base_price = await convert_to_base(float(price_str), cfg)
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("services", []).append(
            {
                "name": name,
                "duration": int(dur_str),
                "price": base_price,
            }
        )
    await update.message.reply_text(
        f"Dodato: {name} ({dur_str}min, {price_str} RSD)\nPošaljite sledeću uslugu ili *gotovo*."
    )
    return True


async def _wizard_apply_template(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    text = update.message.text.strip().lower()
    if text == "ne":
        session.step = "add_service"
        session.data["services"] = []
        await update.message.reply_text(
            "U redu, idemo ručno. Prvo usluge.\n"
            "Pošaljite uslugu u formatu: Ime Trajanje Cena\nPrimer: Šišanje 30 800\nKad završite, napišite *gotovo*."
        )
        return True
    name = text
    if name not in session.data.get("templates", []):
        await update.message.reply_text(
            f"Nepoznat šablon: {name}. Dostupni: {', '.join(session.data['templates'])}"
        )
        return True
    try:
        template_data = load_template(name)
    except FileNotFoundError:
        await update.message.reply_text(f"Šablon '{name}' nije pronađen.")
        return True
    sm = context.bot_data.get("_sessionmaker")
    if sm:
        path = Path(f"config/{context.bot_data.get('_bot_id', 'config')}.toml")
        if not path.exists():
            path = Path("config/config.toml")
        raw = toml.load(path)
        raw = merge_template_additive(template_data, raw)
        raw["bot"]["template"] = name
        atomic_toml_write(path, raw)
        async with sm() as db_session:
            await sync_config_to_db(load_config(context.bot_data.get("_bot_id", "config")), db_session)
    session.step = "ask_employees"
    await update.message.reply_text(
        f"✅ Šablon '{name}' učitan. Sada zaposleni.\nŽelite li da dodate zaposlene? (da/ne)"
    )
    return True


async def _wizard_next_step(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    step = session.step
    data = session.data
    text = update.message.text.strip().lower()

    if step == "add_service":
        sm = context.bot_data.get("_sessionmaker")
        if sm and data.get("services"):
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            async with sm() as db_session:
                owner = await db_session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    for svc in data["services"]:
                        db_session.add(
                            Service(
                                owner_id=owner_obj.id,
                                name=svc["name"],
                                duration_minutes=svc["duration"],
                                price=svc["price"],
                            )
                        )
                    await db_session.commit()

        session.step = "ask_employees"
        await update.message.reply_text("Želite li da dodate zaposlene? (da/ne)")
        return True

    if step == "ask_employees":
        if text == "da":
            session.step = "add_employee"
            session.data["employees"] = []
            await update.message.reply_text("Ime zaposlenog (ili *gotovo*):")
        else:
            session.step = "set_hours"
            await update.message.reply_text("Radno vreme (npr. pon-pet 09-17):")
        return True

    if step == "add_employee":
        session.step = "set_hours"
        if update.message:
            await update.message.reply_text("Radno vreme (npr. pon 09:00 17:00):")
        return True

    if step == "set_hours":
        sm = context.bot_data.get("_sessionmaker")
        if sm and data.get("hours"):
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            async with sm() as db_session:
                owner = await db_session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    day_map = {"pon": 0, "uto": 1, "sre": 2, "čet": 3, "pet": 4, "sub": 5, "ned": 6}
                    for h in data["hours"]:
                        day_name, start_str, end_str = h
                        db_session.add(
                            Schedule(
                                owner_id=owner_obj.id,
                                day_of_week=day_map[day_name],
                                start_time=time.fromisoformat(start_str),
                                end_time=time.fromisoformat(end_str),
                            )
                        )
                    await db_session.commit()
        session.step = "ask_locations"
        if update.message:
            await update.message.reply_text("Imate li više lokacija? (da/ne)")
        return True

    if step == "add_location":
        session.step = "done"
        await _wizard_done(update, context)
        return True

    return False


async def _wizard_ask_employees(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    text = update.message.text.strip().lower()
    if text == "da":
        session.step = "add_employee"
        session.data["employees"] = []
        await update.message.reply_text("Ime zaposlenog (ili *gotovo*):")
    else:
        session.step = "set_hours"
        await update.message.reply_text("Radno vreme (npr. pon-pet 09-17):")
    return True


async def _wizard_add_employee(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    sm = context.bot_data.get("_sessionmaker")
    if sm:
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        async with sm() as db_session:
            owner = await db_session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if owner_obj:
                db_session.add(
                    Employee(
                        owner_id=owner_obj.id,
                        name=text.title(),
                    )
                )
                await db_session.commit()
    if update.message:
        await update.message.reply_text("Ime zaposlenog (ili *gotovo*):")
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("employees", []).append(text)
    return True


async def _wizard_set_hours(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    parts = text.split()
    if len(parts) != 3:
        if update.message:
            await update.message.reply_text(
                "Neispravan format. Koristite: dan HH:MM HH:MM\nPrimer: pon 09:00 17:00"
            )
        return True

    day, start_str, end_str = parts
    valid_days = {"pon", "uto", "sre", "čet", "pet", "sub", "ned"}
    if day not in valid_days:
        if update.message:
            await update.message.reply_text(f"Nepoznat dan: {day}.")
        return True

    try:
        start = time.fromisoformat(start_str)
        end = time.fromisoformat(end_str)
    except ValueError:
        if update.message:
            await update.message.reply_text("Neispravno vreme. Koristite HH:MM.")
        return True

    if start >= end:
        if update.message:
            await update.message.reply_text("Početno vreme mora biti pre završnog.")
        return True

    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("hours", []).append((day, start_str, end_str))
    if update.message:
        await update.message.reply_text(f"Dodato: {day} {start_str}-{end_str}\nJoš jedan ili *gotovo*.")
    return True


async def _wizard_ask_locations(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    text = update.message.text.strip().lower()
    if text == "da":
        session.step = "add_location"
        await update.message.reply_text("Naziv lokacije (ili *gotovo*):")
    else:
        session.step = "done"
        await _wizard_done(update, context)
    return True


async def _wizard_add_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("locations", []).append(text)
    sm = context.bot_data.get("_sessionmaker")
    if sm:
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        async with sm() as db_session:
            owner = await db_session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if owner_obj:
                db_session.add(
                    Location(
                        owner_id=owner_obj.id,
                        name=text,
                        address=text,
                    )
                )
                await db_session.commit()
    await update.message.reply_text("✅ Lokacija dodata.\nJoš jedan ili *gotovo*.")
    return True


async def _wizard_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    # Postavi flag u DB
    sm = context.bot_data.get("_sessionmaker")
    bot_id = context.bot_data.get("_bot_id", "config")
    if sm:
        cfg = load_config(bot_id)
        async with sm() as session:
            result = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner = result.scalar_one_or_none()
            if owner:
                owner.onboarding_complete = True
                await session.commit()

                # Sinhronizuj u config.toml
                from src.profile_loader import atomic_toml_write
                config_path = Path(f"config/{bot_id}.toml")
                if not config_path.exists():
                    config_path = Path("config/config.toml")
                raw = toml.load(config_path)
                raw.setdefault("owner", {})["onboarding_complete"] = True
                atomic_toml_write(config_path, raw)

    end_guidance(context)
    from src.bot.child.utils import build_role_keyboard
    from src.commands.types import get_user_language
    lang = get_user_language(context)
    await update.message.reply_text(
        "Sve je podešeno! 🎉",
        reply_markup=build_role_keyboard(lang, "owner")
    )


async def cmd_setup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data:
        return
    session = context.user_data.get("guidance")
    if session and session.active:
        end_guidance(context)

    await start_owner_wizard(update, context)
