from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from src.services.help import is_help_enabled


async def cmd_help_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    new_value = not is_help_enabled(context)
    context.user_data["help_enabled"] = new_value
    text = "Pomoć: uključena ✅" if new_value else "Pomoć: isključena ❌"
    await update.message.reply_text(text)
