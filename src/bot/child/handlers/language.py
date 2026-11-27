from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from src.bot.child.utils import _owner_is_worker, build_role_keyboard
from src.shared.types import get_user_language


def _resolve_role(update, context):
    """Lazy import of resolve_role to allow patching in tests."""
    from src.bot.child.handlers import resolve_role as _resolve_role
    return _resolve_role(update, context)


async def send_language_keyboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    role = await _resolve_role(update, context)
    lang = get_user_language(context)
    text = {"sr": "Meni je promenjen.", "en": "Menu updated."}.get(lang, "Meni je promenjen.")
    is_worker = _owner_is_worker(context) if role == "owner" else False
    await update.message.reply_text(
        text, reply_markup=build_role_keyboard(lang, role, is_worker=is_worker)
    )