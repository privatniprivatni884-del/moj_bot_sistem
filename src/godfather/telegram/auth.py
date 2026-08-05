from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes


def require_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    owner_id = context.application.bot_data.get("owner_id")
    user = update.effective_user
    if user is None or user.id != owner_id:
        raise Exception("Nisi owner.")
