"""Godfather Telegram: proactive KB review queue (SI-3 v2)."""

from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.father.selfimprove.kb_review import (
    build_digest,
    review_approve,
    review_reject,
)
from src.father.selfimprove.kb_review import (
    format_review_queue as _fmt_review_queue,
)
from src.godfather.telegram.auth import require_owner

logger = logging.getLogger(__name__)

REVIEW_PATTERN = r"^kb_review:(approve|reject):(\d+)$"
EDIT_PATTERN = r"^kb_review:edit:(\d+)$"


def _kb_keyboard(item_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("\u2705 Odobri", callback_data=f"kb_review:approve:{item_id}"),
                InlineKeyboardButton("\u270f\ufe0f Izmeni", callback_data=f"kb_review:edit:{item_id}"),
                InlineKeyboardButton("\u274c Odbaci", callback_data=f"kb_review:reject:{item_id}"),
            ]
        ]
    )


def _is_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        require_owner(update, context)
        return True
    except Exception:
        logger.warning("Non-owner attempted kb_review", exc_info=True)
        return False


async def cmd_kb_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update, context):
        await update.message.reply_text("Nisi vlasnik.")
        return
    db_cfg = context.application.bot_data.get("db_cfg")
    try:
        digest = await build_digest(db_cfg)
    except Exception:
        logger.exception("build_digest failed")
        await update.message.reply_text("\u26a0\ufe0f Gre\u0161ka pri u\u010ditavanju review queue.")
        return
    queue = digest.get("review_queue", [])
    text, count = _fmt_review_queue(queue)
    if count == 0:
        await update.message.reply_text("Nema stavki za pregled.")
        return
    await update.message.reply_text(text, reply_markup=_kb_keyboard(queue[0]["item_id"]))


async def kb_review_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        await query.message.reply_text("Nisi vlasnik.")
        return
    action, item_id = query.data.split(":")[1], int(query.data.split(":")[2])
    db_cfg = context.application.bot_data.get("db_cfg")
    if action == "approve":
        status = await review_approve(db_cfg, item_id, reviewer="owner")
        await query.message.reply_text(f"\u2705 Odobreno (status: {status}).")
    elif action == "reject":
        status = await review_reject(db_cfg, item_id, reviewer="owner")
        await query.message.reply_text(f"\u274c Odbijeno (status: {status}).")


async def kb_review_edit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        await query.message.reply_text("Nisi vlasnik.")
        return
    item_id = int(query.data.split(":")[2])
    context.user_data["kb_edit_id"] = item_id
    await query.message.reply_text("Unesite ispravljen odgovor (jedna poruka):")


async def kb_review_edit_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update, context):
        await update.message.reply_text("Nisi vlasnik.")
        return
    item_id = context.user_data.get("kb_edit_id")
    if not item_id:
        from src.godfather.telegram.proposal_callbacks import gap_edit_text_handler

        await gap_edit_text_handler(update, context)
        return
    edited = (update.message.text or "").strip()
    if not edited:
        await update.message.reply_text("Odgovor ne sme biti prazan.")
        return
    db_cfg = context.application.bot_data.get("db_cfg")
    status = await review_approve(db_cfg, int(item_id), edited_answer=edited, reviewer="owner")
    context.user_data.pop("kb_edit_id", None)
    await update.message.reply_text(f"\u2705 Sa\u010duvano (status: {status}).")
