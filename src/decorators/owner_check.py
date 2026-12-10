"""Decorator for owner-only handlers."""
from functools import wraps
from typing import Callable

from telegram import Update
from telegram.ext import ContextTypes

from src.config import load_config


def require_owner(func: Callable) -> Callable:
    """Decorator that ensures only the owner can execute the handler.

    Usage:
        @require_owner
        async def my_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
            # handler code
    """
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user = update.effective_user
        if not user:
            if update.message:
                await update.message.reply_text("Nije moguće identifikovati korisnika.")
            elif update.callback_query:
                await update.callback_query.answer("Nije moguće identifikovati korisnika.")
            return

        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        if user.id != cfg.bot.owner_id:
            if update.message:
                await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
            elif update.callback_query:
                await update.callback_query.answer("Samo vlasnik može da koristi ovu komandu.")
            return

        return await func(update, context, *args, **kwargs)

    return wrapper
