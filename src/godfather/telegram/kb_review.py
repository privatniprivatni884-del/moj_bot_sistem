"""Godfather Telegram: proactive KB review queue (SI-3 v2)."""

from __future__ import annotations

import datetime as _dt
import logging
import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.father.selfimprove.kb_review import (
    build_digest,
    format_review_queue,
    review_approve,
    review_reject,
)
from src.godfather.telegram.auth import require_owner

logger = logging.getLogger(__name__)

REVIEW_PATTERN = r"^kb_review:(approve|reject):(\d+)$"
EDIT_PATTERN = r"^kb_review:edit:(\d+)$"


def _digest_text_for(digest: dict) -> str:
    stats = digest.get("stats", {})
    lines = [
        "\U0001F4CB Dnevni pregled KB predloga",
        f"auto: {stats.get('auto_written', 0)} | review: {stats.get('review_pending', 0)} "
        f"| odobreno: {stats.get('approved', 0)} | odbijeno: {stats.get('rejected', 0)} "
        f"| failed: {stats.get('failed', 0)}",
    ]
    text, count = format_review_queue(digest.get("review_queue", []))
    if count:
        lines.append(text)
    cross_bot = digest.get("cross_bot_review_queue", [])
    if cross_bot:
        lines.append("\n\U0001F517 Cross-bot review:")
        for it in cross_bot:
            lines.append(
                f"{it.get('bot_id', '?')} | \"{it.get('question', '')}\" | "
                f"{it.get('intent', '')} | conf {it.get('confidence', 0.0):.2f}\n"
                f"   \U0001F4AC {it.get('generated_answer', '')}"
            )
    return "\n".join(lines)


async def send_digest(application, db_cfg) -> int:
    digest = await build_digest(db_cfg)
    owner_id = application.bot_data.get("owner_id") or os.environ.get("GODFATHER_OWNER_ID")
    if not owner_id:
        return 0
    text = _digest_text_for(digest)
    if not digest.get("review_queue") and not digest.get("cross_bot_review_queue"):
        return 0
    await application.bot.send_message(int(owner_id), text)
    return 1


async def send_digest_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        app = context.application
        await send_digest(app, app.bot_data.get("db_cfg"))
    except Exception:
        logger.exception("Periodic KB digest failed")


def register_jobs(application) -> None:
    if os.environ.get("KB_DIGEST_ENABLED", "false").lower() == "true":
        application.job_queue.run_daily(
            send_digest_job, time=_dt.time(hour=6, minute=0)
        )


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
    text, count = format_review_queue(queue)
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
