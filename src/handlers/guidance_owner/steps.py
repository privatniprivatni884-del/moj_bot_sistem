from __future__ import annotations

from datetime import time

from telegram import Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.services.currency import convert_to_base
from src.services.guidance import GuidanceSession
from src.handlers.guidance_owner.services import (
    apply_template,
    get_owner_id,
    save_employee,
    save_hours,
    save_location,
    save_services,
)


async def wizard_add_service(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle adding a service during wizard."""
    if not update.message or not update.message.text or not context.user_data:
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


async def wizard_apply_template(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle template selection during wizard."""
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
    sm = context.bot_data.get("_sessionmaker")
    bot_id = context.bot_data.get("_bot_id", "config")
    try:
        await apply_template(sm, bot_id, name)
    except FileNotFoundError:
        await update.message.reply_text(f"Šablon '{name}' nije pronađen.")
        return True
    session.step = "ask_employees"
    await update.message.reply_text(
        f"✅ Šablon '{name}' učitan. Sada zaposleni.\nŽelite li da dodate zaposlene? (da/ne)"
    )
    return True


async def wizard_ask_employees(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Ask if user wants to add employees."""
    if not update.message or not update.message.text or not context.user_data:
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


async def wizard_add_employee(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle adding an employee during wizard."""
    if not update.message or not update.message.text or not context.user_data:
        return False
    text = update.message.text.strip()
    sm = context.bot_data.get("_sessionmaker")
    bot_id = context.bot_data.get("_bot_id", "config")
    owner_id = await get_owner_id(sm, bot_id)
    if owner_id:
        await save_employee(sm, bot_id, owner_id, text)
    await update.message.reply_text("Ime zaposlenog (ili *gotovo*):")
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("employees", []).append(text)
    return True


async def wizard_set_hours(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle setting working hours during wizard."""
    if not update.message or not update.message.text or not context.user_data:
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


async def wizard_ask_locations(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Ask if user has multiple locations."""
    if not update.message or not update.message.text or not context.user_data:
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
        await wizard_done(update, context)
    return True


async def wizard_add_location(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle adding a location during wizard."""
    if not update.message or not update.message.text or not context.user_data:
        return False
    text = update.message.text.strip()
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("locations", []).append(text)
    sm = context.bot_data.get("_sessionmaker")
    bot_id = context.bot_data.get("_bot_id", "config")
    owner_id = await get_owner_id(sm, bot_id)
    if owner_id:
        await save_location(sm, bot_id, owner_id, text)
    if update.message:
        await update.message.reply_text("✅ Lokacija dodata.\nJoš jedan ili *gotovo*.")
    return True


async def wizard_next_step(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle 'gotovo' command to advance to next wizard step."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session or not session.active or session.flow != "wizard":
        return False
    step = session.step
    data = session.data
    text = update.message.text.strip().lower()

    if step == "add_service":
        sm = context.bot_data.get("_sessionmaker")
        bot_id = context.bot_data.get("_bot_id", "config")
        owner_id = await get_owner_id(sm, bot_id)
        if owner_id:
            await save_services(sm, bot_id, owner_id, data.get("services", []))

        session.step = "ask_employees"
        if update.message:
            await update.message.reply_text("Želite li da dodate zaposlene? (da/ne)")
        return True

    if step == "ask_employees":
        if text == "da":
            session.step = "add_employee"
            session.data["employees"] = []
            if update.message:
                await update.message.reply_text("Ime zaposlenog (ili *gotovo*):")
        else:
            session.step = "set_hours"
            if update.message:
                await update.message.reply_text("Radno vreme (npr. pon-pet 09-17):")
        return True

    if step == "add_employee":
        session.step = "set_hours"
        if update.message:
            await update.message.reply_text("Radno vreme (npr. pon 09:00 17:00):")
        return True

    if step == "set_hours":
        if context.user_data is None:
            return False
        sm = context.bot_data.get("_sessionmaker")
        bot_id = context.bot_data.get("_bot_id", "config")
        owner_id = await get_owner_id(sm, bot_id)
        if owner_id:
            await save_hours(sm, bot_id, owner_id, data.get("hours", []))
        session.step = "ask_locations"
        if update.message:
            await update.message.reply_text("Imate li više lokacija? (da/ne)")
        return True

    if step == "add_location":
        session.step = "done"
        await wizard_done(update, context)
        return True

    return False


async def wizard_done(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Complete the wizard and show success message."""
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    bot_id = context.bot_data.get("_bot_id", "config")
    owner_id = await get_owner_id(sm, bot_id)
    if owner_id:
        await complete_onboarding(sm, bot_id, owner_id)

    from src.services.guidance import end_guidance
    end_guidance(context)
    from src.bot.child.utils import build_role_keyboard
    from src.commands.types import get_user_language
    lang = get_user_language(context)
    await update.message.reply_text(
        "Sve je podešeno! 🎉",
        reply_markup=build_role_keyboard(lang, "owner")
    )


# Import complete_onboarding for wizard_done
from src.handlers.guidance_owner.services import complete_onboarding