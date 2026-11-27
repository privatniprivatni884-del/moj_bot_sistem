from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from src.bot.child.owner_appointments import _owner_appointments_text
from src.bot.child.owner_menus import (
    _owner_command_keyboard,
    _owner_glavni_keyboard,
    _owner_podesavanja_keyboard,
    _termini_keyboard,
)
from src.bot.child.owner_views import _OWNER_SUBMENU_TITLE, _show_owner_section
from src.bot.child.ui_labels import close_markup


def _resolve_role(update, context):
    """Lazy import of resolve_role to allow patching in tests."""
    from src.bot.child.handlers import resolve_role as _resolve_role
    return _resolve_role(update, context)


async def handle_owner_submenu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    data = query.data
    is_owner = await _resolve_role(update, context) == "owner"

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