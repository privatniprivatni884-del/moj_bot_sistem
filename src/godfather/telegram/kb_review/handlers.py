"""Message and callback handlers for KB review."""

from __future__ import annotations

from telegram import Message, Update
from telegram.ext import ContextTypes

from .keyboards import EDIT_PATTERN, PAGE_PATTERN, REVIEW_PATTERN
from .services import (
    _review_decision,
    _show_details,
    _show_page,
)
from .utils import _is_owner, _parse_kb_review_args

# Re-export patterns for backward compatibility
__all__ = [
    "REVIEW_PATTERN",
    "EDIT_PATTERN",
    "PAGE_PATTERN",
    "cmd_kb_review",
    "kb_review_callback",
    "kb_review_edit_handler",
    "kb_review_edit_text_handler",
]


async def cmd_kb_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /kb_review command."""
    if not update.message:
        return
    if not _is_owner(update, context):
        await update.message.reply_text("Nisi vlasnik.")
        return
    status, bot_id, limit, page = _parse_kb_review_args(context.args)
    db_cfg = context.application.bot_data.get("db_cfg")
    try:
        from .services import _fetch_review_queue, format_review_queue
        items, total = await _fetch_review_queue(db_cfg, status, bot_id, limit, page)
    except Exception:
        import logging
        logger = logging.getLogger(__name__)
        logger.exception("fetch review queue failed")
        await update.message.reply_text("\u26a0\ufe0f Gre\u0161ka pri u\u010ditavanju review queue.")
        return
    if context.user_data:
        context.user_data["kb_review_filter"] = {
            "status": status, "bot_id": bot_id, "limit": limit,
        }
    from .services import format_review_queue
    text, count = format_review_queue(items)
    if count == 0:
        await update.message.reply_text("Nema stavki za pregled.")
        return
    total_pages = max(1, (total + limit - 1) // limit)
    if total_pages > 1:
        text = f"{text}\nStrana {page} od {total_pages}"
    from .keyboards import _kb_keyboard
    await update.message.reply_text(
        text, reply_markup=_kb_keyboard(items[0]["item_id"], page, total_pages)
    )


async def kb_review_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle kb_review callback queries (approve, reject, requeue, details, page)."""
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        if isinstance(query.message, Message):
            await query.message.reply_text("Nisi vlasnik.")
        return
    if not query.data:
        return
    parts = query.data.split(":")
    if len(parts) < 3:
        return
    action = parts[1]
    db_cfg = context.application.bot_data.get("db_cfg")
    if action == "page":
        try:
            page = max(1, int(parts[2]))
        except ValueError:
            return
        await _show_page(query, context, db_cfg, page)
        return
    try:
        item_id = int(parts[2])
    except ValueError:
        return
    reviewer_tg_id = update.effective_user.id if update.effective_user else None
    if action == "approve":
        status = await _review_decision(db_cfg, item_id, "APPROVED", reviewer_tg_id=reviewer_tg_id)
        if isinstance(query.message, Message):
            await query.message.reply_text(f"\u2705 Odobreno (status: {status}).")
    elif action == "reject":
        status = await _review_decision(db_cfg, item_id, "REJECTED", reviewer_tg_id=reviewer_tg_id)
        if isinstance(query.message, Message):
            await query.message.reply_text(f"\u274c Odbijeno (status: {status}).")
    elif action == "requeue":
        status = await _review_decision(db_cfg, item_id, "REQUEUED", reviewer_tg_id=reviewer_tg_id)
        if isinstance(query.message, Message):
            await query.message.reply_text(f"\U0001F504 Requeue (status: {status}).")
    elif action == "details":
        await _show_details(query, db_cfg, item_id)


async def kb_review_edit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle edit callback - prompts for edited answer."""
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        if isinstance(query.message, Message):
            await query.message.reply_text("Nisi vlasnik.")
        return
    if not query.data:
        return
    item_id = int(query.data.split(":")[2])
    if context.user_data:
        context.user_data["kb_edit_id"] = item_id
    if isinstance(query.message, Message):
        await query.message.reply_text("Unesite ispravljen odgovor (jedna poruka):")


async def kb_review_edit_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle text input for edited KB answer."""
    if not _is_owner(update, context):
        if update.message:
            await update.message.reply_text("Nisi vlasnik.")
        return
    if not context.user_data:
        return
    item_id = context.user_data.get("kb_edit_id")
    if not item_id:
        from src.godfather.telegram.proposal_callbacks import gap_edit_text_handler
        await gap_edit_text_handler(update, context)
        return
    if not update.message or not update.message.text:
        return
    edited = update.message.text.strip()
    if not edited:
        if update.message:
            await update.message.reply_text("Odgovor ne sme biti prazan.")
        return
    db_cfg = context.application.bot_data.get("db_cfg")
    reviewer_tg_id = update.effective_user.id if update.effective_user else None
    status = await _review_decision(db_cfg, int(item_id), "EDITED", edited_answer=edited, reviewer_tg_id=reviewer_tg_id)
    if context.user_data:
        context.user_data.pop("kb_edit_id", None)
    if update.message:
        await update.message.reply_text(f"\u2705 Sa\u010duvano (status: {status}).")
