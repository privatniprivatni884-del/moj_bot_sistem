from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

import src.bot.child as _child
from src.bot.child.owner_menus import (
    _owner_command_keyboard,
    _owner_glavni_keyboard,
    _owner_podesavanja_keyboard,
    _termini_keyboard,
)
from src.bot.child.owner_views import (  # noqa: F401
    _OWNER_SUBMENU_TITLE,
    _owner_commands_text,
    _show_owner_section,
)
from src.bot.child.utils import (
    MENU_HANDLERS,
    SCOPE_KEY,
    _get_scope,
    _menu_action,
    _owner_is_worker,
    _store_scope,
    build_role_keyboard,
)
from src.models.child import Employee, Service
from src.services.guidance import resolve_role
from src.services.registry_client import send_event_to_father

logger = logging.getLogger(__name__)

# Re-exports for backward compatibility
__all__ = [
    "SCOPE_KEY",
    "MENU_HANDLERS",
    "_menu_action",
    "_get_scope",
    "_store_scope",
    "_maybe_start_onboarding",
    "on_start_wizard_click",
    "health",
    "send_language_keyboard",
    "start",
    "show_owner_appointments",
    "handle_owner_submenu_callback",
    "on_menu_text",
]


async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.models.child import Owner, Schedule

    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.id == owner_id))
        owner = result.scalar_one_or_none()
        if not owner:
            return

        # 1. Brza provera: DB flag
        if owner.onboarding_complete:
            return

        # 2. Fallback implicit: usluge + radno vreme
        has_service = await session.execute(
            select(Service.id).where(Service.owner_id == owner_id).limit(1)
        )
        has_schedule = await session.execute(
            select(Schedule.id).where(Schedule.owner_id == owner_id).limit(1)
        )
        if has_service.scalar_one_or_none() is not None and has_schedule.scalar_one_or_none() is not None:
            owner.onboarding_complete = True
            await session.commit()
            return

        # 3. Pokreće wizard
        from src.handlers.guidance_owner import start_owner_wizard
        await start_owner_wizard(update, context)


async def on_start_wizard_click(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Callback za 'Počni podešavanje' dugme na welcome ekranu."""
    if update.callback_query:
        query = update.callback_query
        await query.answer()
        from src.handlers.guidance_owner import start_owner_wizard
        await start_owner_wizard(update, context)


async def _activate_employee_invite(
    update: Update, context: ContextTypes.DEFAULT_TYPE, code: str
) -> None:
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
    sm = context.bot_data.get("_sessionmaker")
    user = update.effective_user
    if not sm or not user:
        return

    async with sm() as session:
        result = await session.execute(select(Employee).where(Employee.invite_code == code))
        emp = result.scalar_one_or_none()
        if not emp:
            logger.warning("Unknown or used employee invite code: %s", code)
            return
        if emp.telegram_id is None:
            emp.telegram_id = user.id
        emp.invite_code = None
        await session.commit()
        employee_name = emp.name

    await send_event_to_father(
        bot_id,
        "employee_invite_activated",
        {"employee_name": employee_name, "telegram_id": user.id},
    )


async def _send_client_visit_event(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
    user = update.effective_user
    if not user or user.id is None:
        return
    today = datetime.now(timezone.utc).date().isoformat()
    if context.user_data and context.user_data.get("_client_visit_date") == today:
        return
    if context.user_data:
        context.user_data["_client_visit_date"] = today
    await send_event_to_father(
        bot_id,
        "client_visit",
        {
            "client_telegram_id": user.id,
            "client_name": user.first_name or "",
            "date": today,
        },
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
    cfg = _child.load_config(bot_id)
    owner_id = context.bot_data.get("_owner_id") or cfg.bot.owner_id
    scope = _get_scope(update, owner_id)
    _store_scope(context, scope)

    if context.args and context.args[0].startswith("zaposleni_"):
        code = context.args[0][len("zaposleni_") :]
        await _activate_employee_invite(update, context, code)

    role = await resolve_role(update, context)
    from src.commands.types import get_user_language

    lang = get_user_language(context)
    user = update.effective_user
    name = user.first_name if user else ""

    if role == "owner":
        from telegram import InlineKeyboardButton, InlineKeyboardMarkup

        from src.models.child import Owner

        # Check if onboarding is already complete
        sm = context.bot_data.get("_sessionmaker")
        owner_db_id = context.bot_data.get("_owner_db_id")
        onboarding_complete = False
        if sm and owner_db_id:
            async with sm() as session:
                result = await session.execute(
                    select(Owner).where(Owner.id == owner_db_id)
                )
                owner_obj = result.scalar_one_or_none()
                if owner_obj:
                    onboarding_complete = owner_obj.onboarding_complete

        if onboarding_complete:
            # Onboarding done - show owner menu keyboard
            welcome_text = f"Dobrodošli {name}! 👋"
            if update.message:
                await update.message.reply_text(
                    welcome_text, reply_markup=build_role_keyboard(lang, "owner")
                )
        else:
            # Onboarding not done - show wizard start button
            welcome_text = (
                f"Dobrodošli {name}! 👋\n\n"
                "Ovaj bot vam pomaže da upravljate zakazivanjem, zaposlenima i klijentima.\n"
                "Kliknite dugme ispod da počnete podešavanje."
            )
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("🚀 Počni podešavanje", callback_data="start_wizard")
            ]])
            if update.message:
                await update.message.reply_text(welcome_text, reply_markup=keyboard)

        await _maybe_start_onboarding(update, context)
    elif role == "employee":
        welcome_text = (
            f"Dobrodošli {name}! 👷\n\n"
            "Kao zaposleni možete:\n"
            "• Pregledati svoje termine za danas\n"
            "• Videti ceo nedeljni raspored\n"
            "• Otkazati/premeštati termine"
        )
        if update.message:
            await update.message.reply_text(welcome_text, reply_markup=build_role_keyboard(lang, "employee"))
    else:
        try:
            await _send_client_visit_event(update, context)
        except Exception:
            logger.exception("client_visit event failed")
        if role == "client":
            welcome_text = (
                f"Dobrodošli {name}! 🙋\n\n"
                "Možete:\n"
                "• Zakazati novi termin\n"
                "• Pregledati svoje buduće termine\n"
                "• Otkazati postojeći termin"
            )
            from src.handlers.guidance import _append_promotions_text

            welcome_text = await _append_promotions_text(context, welcome_text, role)
            if update.message:
                await update.message.reply_text(welcome_text, reply_markup=build_role_keyboard(lang, "client"))
        else:
            text = "Dobrodošli! Izaberite opciju:"
            if update.message:
                await update.message.reply_text(text, reply_markup=build_role_keyboard(lang, role))


async def send_language_keyboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.commands.types import get_user_language

    role = await resolve_role(update, context)
    lang = get_user_language(context)
    text = {"sr": "Meni je promenjen.", "en": "Menu updated."}.get(lang, "Meni je promenjen.")
    is_worker = _owner_is_worker(context) if role == "owner" else False
    if update.message:
        await update.message.reply_text(
            text, reply_markup=build_role_keyboard(lang, role, is_worker=is_worker)
        )


async def health(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message:
        await update.message.reply_text("OK")


async def show_owner_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from datetime import date

    from src.bot.child.owner_appointments import _owner_appointments_text
    from src.models.child import Appointment

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        if update.message:
            await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    owner_id = context.bot_data.get("_owner_db_id")
    if await _owner_appointments_text(sm, owner_id, None) is None:
        if update.message:
            await update.message.reply_text("Nema predstojećih termina.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.owner_id == owner_id)
            .where(Appointment.appointment_date >= date.today())
            .where(Appointment.status == "confirmed")
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    for a in apts:
        date_str = a.appointment_date.strftime("%d.%m.%Y")
        time_str = a.start_time.strftime("%H:%M")
        name = a.client_name or "nepoznato"
        text = f"📅 {date_str} {time_str}\n👤 {name}"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✏️ Izmeni", callback_data=f"edit_sel:{a.id}")]])
        if update.message:
            await update.message.reply_text(text, reply_markup=kb)


async def handle_owner_submenu_callback(update, context):
    if not update.callback_query:
        return
    query = update.callback_query
    data = query.data
    is_owner = await resolve_role(update, context) == "owner"

    if data == "sub:close":
        await query.answer()
        await query.edit_message_text("Meni zatvoren.")
        return

    if not is_owner:
        await query.answer("Nedovoljne privilegije.")
        return

    await query.answer()
    section = data.split(":", 1)[1]
    if section == "list_termini":
        from src.bot.child.owner_appointments import _owner_appointments_text
        from src.bot.child.ui_labels import close_markup

        sm = context.bot_data.get("_sessionmaker")
        owner_id = context.bot_data.get("_owner_db_id")
        if not sm or not owner_id:
            await query.edit_message_text("Baza nije dostupna.", reply_markup=close_markup())
            return
        text = await _owner_appointments_text(sm, owner_id, None)
        if text is None:
            await query.edit_message_text("Nema predstojećih termina.", reply_markup=close_markup())
            return
        await query.edit_message_text(text, reply_markup=close_markup())
        return
    if section.startswith("back"):
        origin = section.split(":", 1)[1] if ":" in section else "podesavanja"
        if origin == "termini":
            kb, title = _termini_keyboard(), "📅 Termini:"
        elif origin in ("usluge", "izvestaji"):
            kb, title = _owner_glavni_keyboard(), "🏠 Glavni meni:"
        else:
            kb, title = _owner_podesavanja_keyboard(), "⚙️ Podešavanja:"
        await query.edit_message_text(title, reply_markup=kb)
        return
    if section.startswith("glavni"):
        target = section.split(":", 1)[1]
        if target == "termini":
            await query.edit_message_text("📅 Termini:", reply_markup=_termini_keyboard())
            return
        if target == "podesavanja":
            await query.edit_message_text(
                "⚙️ Podešavanja:", reply_markup=_owner_podesavanja_keyboard()
            )
            return
        kb = _owner_command_keyboard(target)
        if kb is None:
            await query.edit_message_text("Nema komandi u ovoj sekciji.")
            return
        title = _OWNER_SUBMENU_TITLE.get(target, target)
        await query.edit_message_text(f"{title}:", reply_markup=kb)
        return
    kb = _owner_command_keyboard(section)
    if kb is None:
        await query.edit_message_text("Nema komandi u ovoj sekciji.")
        return
    title = _OWNER_SUBMENU_TITLE.get(section, section)
    await query.edit_message_text(f"{title}:", reply_markup=kb)


async def on_menu_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return
    action = _menu_action(update.message.text)
    if action is None:
        return
    from telegram.ext import ApplicationHandlerStop

    if action in ("book", "usluge"):
        role = await resolve_role(update, context)
        if role == "employee":
            from src.commands.types import get_user_language

            if update.message:
                await update.message.reply_text(
                    "Prijavljeni ste kao zaposleni — ovde vidite svoj raspored i termine.\n"
                    "Termine za klijente zakazuje vlasnik.",
                    reply_markup=build_role_keyboard(get_user_language(context), "employee"),
                )
            raise ApplicationHandlerStop
    if action == "book":
        await _child.show_services_for_booking(update, context)
    elif action == "cancel_apt":
        await _child.show_my_appointments(update, context)
    elif action == "usluge":
        if await resolve_role(update, context) == "owner":
            await _show_owner_section(update, context, "usluge")
        else:
            await _child.show_services(update, context)
    elif action in ("my_appts", "termini"):
        role = await resolve_role(update, context)
        if role == "employee":
            await _child.show_employee_appointments(update, context)
        elif role == "owner":
            if action == "termini":
                if update.message:
                    await update.message.reply_text("📅 Termini:", reply_markup=_termini_keyboard())
            elif _owner_is_worker(context):
                await _child.show_employee_appointments(update, context)
            else:
                await _child.show_owner_appointments(update, context)
        else:
            await _child.show_my_appointments_view(update, context)
    elif action == "izvestaji":
        if await resolve_role(update, context) == "owner":
            await _show_owner_section(update, context, "izvestaji")
    elif action == "podesavanja":
        if await resolve_role(update, context) == "owner":
            if update.message:
                await update.message.reply_text(
                    "⚙️ Podešavanja:", reply_markup=_owner_podesavanja_keyboard()
                )
    elif action == "my_schedule":
        await _child.show_employee_schedule(update, context)
    elif action == "my_services":
        await _child.show_employee_services(update, context)
    elif action == "my_profile":
        await _child.show_employee_profile(update, context)
    elif action == "info":
        await _child.show_client_info(update, context)
    elif action == "language":
        await send_language_keyboard(update, context)
    raise ApplicationHandlerStop
