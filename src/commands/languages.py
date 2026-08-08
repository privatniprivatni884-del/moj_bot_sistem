from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

SUPPORTED_LANGUAGES: list[str] = ["sr", "en"]
DEFAULT_LANGUAGE = "sr"

_LANG_NAMES = {"sr": "srpski", "en": "engleski"}


def get_user_language(context: ContextTypes.DEFAULT_TYPE) -> str:
    ud = context.user_data or {}
    lang = ud.get("lang")
    return lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


async def cmd_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = (context.args or [])
    if not args:
        available = ", ".join(f"{c} ({_LANG_NAMES[c]})" for c in SUPPORTED_LANGUAGES)
        await update.message.reply_text(f"Aktivni jezici: {available}")
        return
    lang = args[0].lower()
    if lang not in SUPPORTED_LANGUAGES:
        available = ", ".join(SUPPORTED_LANGUAGES)
        await update.message.reply_text(f"Nepoznat jezik. Podržani: {available}")
        return
    context.user_data["lang"] = lang
    await update.message.reply_text(f"Jezik promenjen na: {_LANG_NAMES[lang]}.")
    if isinstance(context.bot_data, dict):
        from src.bot.child.handlers import send_language_keyboard

        await send_language_keyboard(update, context)
