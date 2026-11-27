from __future__ import annotations

from telegram import InlineKeyboardMarkup
from telegram.ext import ContextTypes


async def send_reply(
    reply_target,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Send reply to either a message or callback query."""
    if hasattr(reply_target, "edit_message_text"):
        await reply_target.edit_message_text(text, reply_markup=reply_markup)
    else:
        await reply_target.reply_text(text, reply_markup=reply_markup)


async def render_discount_type(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Render discount type selection message."""
    from src.handlers.promotion.keyboards import get_discount_keyboard

    await query.edit_message_text(
        "Izaberite vrstu umanjenja:",
        reply_markup=get_discount_keyboard(),
    )