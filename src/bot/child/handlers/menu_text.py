from __future__ import annotations

from telegram import Update
from telegram.ext import ApplicationHandlerStop, ContextTypes

import src.bot.child as _child
from src.bot.child.owner_menus import _owner_podesavanja_keyboard, _termini_keyboard
from src.bot.child.owner_views import _show_owner_section
from src.bot.child.utils import _menu_action, _owner_is_worker
from src.bot.child.handlers.language import send_language_keyboard


def _resolve_role(update, context):
    """Lazy import of resolve_role to allow patching in tests."""
    from src.bot.child.handlers import resolve_role as _resolve_role
    return _resolve_role(update, context)


async def on_menu_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    action = _menu_action(update.message.text)
    if action is None:
        return

    if action in ("book", "usluge"):
        role = await _resolve_role(update, context)
        if role == "employee":
            from src.shared.types import get_user_language

            await update.message.reply_text(
                "Prijavljeni ste kao zaposleni — ovde vidite svoj raspored i termine.\n"
                "Termine za klijente zakazuje vlasnik.",
                reply_markup=_child.build_role_keyboard(get_user_language(context), "employee"),
            )
            raise ApplicationHandlerStop
    if action == "book":
        await _child.show_services_for_booking(update, context)
    elif action == "cancel_apt":
        await _child.show_my_appointments(update, context)
    elif action == "usluge":
        if await _resolve_role(update, context) == "owner":
            await _show_owner_section(update, context, "usluge")
        else:
            await _child.show_services(update, context)
    elif action in ("my_appts", "termini"):
        role = await _resolve_role(update, context)
        if role == "employee":
            await _child.show_employee_appointments(update, context)
        elif role == "owner":
            if action == "termini":
                await update.message.reply_text("📅 Termini:", reply_markup=_termini_keyboard())
            elif _owner_is_worker(context):
                await _child.show_employee_appointments(update, context)
            else:
                await _child.show_owner_appointments(update, context)
        else:
            await _child.show_my_appointments_view(update, context)
    elif action == "izvestaji":
        if await _resolve_role(update, context) == "owner":
            await _show_owner_section(update, context, "izvestaji")
    elif action == "podesavanja":
        if await _resolve_role(update, context) == "owner":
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