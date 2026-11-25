"""Godfather Telegram: proactive KB review queue (SI-3 v2)."""

from __future__ import annotations

import datetime as _dt
import logging
import os

from sqlalchemy import func, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.ext import ContextTypes

from src.father.selfimprove import kb_review as kb_review_service
from src.father.selfimprove.kb_review import (
    build_digest,
    complete_review,
    format_review_queue,
    get_sla_status,
    log_review_action,
)
from src.father.selfimprove.proactive_kb import _get_owner_by_bot_id
from src.godfather.telegram.auth import require_owner
from src.models.child import KnowledgeBase, Owner
from src.models.father import ProactiveKBQueue

logger = logging.getLogger(__name__)

REVIEW_PATTERN = r"^kb_review:(approve|reject|requeue|details):(\d+)$"
EDIT_PATTERN = r"^kb_review:edit:(\d+)$"
PAGE_PATTERN = r"^kb_review:page:(\d+)$"

_KB_STATUSES = ("review", "auto_written", "pending", "failed", "all")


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


def _kb_keyboard(item_id: int, page: int = 1, total_pages: int = 1) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("\u2705 Odobri", callback_data=f"kb_review:approve:{item_id}"),
            InlineKeyboardButton("\u270f\ufe0f Izmeni", callback_data=f"kb_review:edit:{item_id}"),
            InlineKeyboardButton("\u274c Odbaci", callback_data=f"kb_review:reject:{item_id}"),
        ],
        [
            InlineKeyboardButton("\U0001F504 Requeue", callback_data=f"kb_review:requeue:{item_id}"),
            InlineKeyboardButton("\U0001F4CB Detalji", callback_data=f"kb_review:details:{item_id}"),
        ],
    ]
    if total_pages > 1:
        nav = []
        if page > 1:
            nav.append(
                InlineKeyboardButton("\u25c0", callback_data=f"kb_review:page:{page - 1}")
            )
        nav.append(
            InlineKeyboardButton(f"{page}/{total_pages}", callback_data=f"kb_review:page:{page}")
        )
        if page < total_pages:
            nav.append(
                InlineKeyboardButton("\u25b6", callback_data=f"kb_review:page:{page + 1}")
            )
        rows.append(nav)
    return InlineKeyboardMarkup(rows)


def _is_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        require_owner(update, context)
        return True
    except Exception:
        logger.warning("Non-owner attempted kb_review", exc_info=True)
        return False


def _parse_kb_review_args(args) -> tuple[str, str | None, int, int]:
    status, bot_id, limit, page = "review", None, 10, 1
    if not isinstance(args, list):
        return status, bot_id, limit, page
    for arg in args:
        token = (arg or "").lower()
        if token in _KB_STATUSES:
            status = token
        elif token.startswith("limit="):
            try:
                limit = int(token.split("=", 1)[1])
            except (ValueError, IndexError):
                pass
        elif token.startswith("page="):
            try:
                page = max(1, int(token.split("=", 1)[1]))
            except (ValueError, IndexError):
                pass
        else:
            bot_id = arg
    return status, bot_id, max(1, min(limit, 50)), page


def _queue_item_dict(item: ProactiveKBQueue) -> dict:
    return {
        "item_id": item.id, "bot_id": item.bot_id, "question": item.question_text,
        "intent": item.intent, "language": item.language, "confidence": item.confidence,
        "generated_answer": item.generated_answer, "template": item.template,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


async def _fetch_review_queue(
    db_cfg, status: str, bot_id: str | None, limit: int, page: int
) -> tuple[list[dict], int]:
    sm = kb_review_service.get_sessionmaker(db_cfg)
    async with sm() as session:
        stmt = select(ProactiveKBQueue)
        if status and status != "all":
            stmt = stmt.where(ProactiveKBQueue.status == status)
        if bot_id:
            stmt = stmt.where(ProactiveKBQueue.bot_id == bot_id)
        total = (await session.execute(
            select(func.count()).select_from(stmt.subquery())
        )).scalar_one()
        rows = (await session.execute(
            stmt.order_by(ProactiveKBQueue.confidence.desc(), ProactiveKBQueue.created_at)
            .limit(limit)
            .offset((page - 1) * limit)
        )).scalars().all()
    return [_queue_item_dict(i) for i in rows], total


async def _review_decision(
    db_cfg,
    item_id: int,
    decision: str,
    *,
    edited_answer: str | None = None,
    reviewer_tg_id: int | None = None,
) -> str:
    sm = kb_review_service.get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one_or_none()
        if item is None or item.status != "review":
            return item.status if item is not None else "missing"
        reviewer_id = None
        if reviewer_tg_id is not None:
            owner = (await session.execute(
                select(Owner).where(Owner.telegram_id == reviewer_tg_id)
            )).scalar_one_or_none()
            reviewer_id = owner.id if owner else None
        old_answer = item.generated_answer or ""
        new_answer = edited_answer if edited_answer is not None else old_answer
        if decision in ("APPROVED", "EDITED"):
            owner = await _get_owner_by_bot_id(item.bot_id, session)
            if owner and new_answer:
                session.add(KnowledgeBase(
                    owner_id=owner.id, question=item.question_text, answer=new_answer,
                    answered=True, proactive_source=True, confidence=item.confidence,
                    template=item.template, source_question_id=item.id,
                ))
            if decision == "EDITED":
                item.generated_answer = new_answer
            item.status = "approved"
            complete_review(
                item, decision, session=session,
                old_answer=old_answer, new_answer=new_answer,
                comment=None, reviewer_id=reviewer_id,
            )
        elif decision == "REJECTED":
            item.status = "rejected"
            complete_review(
                item, decision, session=session, old_answer=old_answer, new_answer=None,
                comment=None, reviewer_id=reviewer_id,
            )
            log_review_action(
                item.id, reviewer_id, decision, old_answer=old_answer,
                new_answer=None, session=session,
            )
        elif decision == "REQUEUED":
            item.status = "pending"
            item.next_retry_at = None
            item.review_assignee_id = None
            complete_review(
                item, decision, session=session, old_answer=old_answer, new_answer=None,
                comment=None, reviewer_id=reviewer_id,
            )
            log_review_action(
                item.id, reviewer_id, decision, old_answer=old_answer,
                new_answer=None, session=session,
            )
        item.reviewed_by = "owner"
        item.reviewed_at = func.now()
        await session.commit()
    return item.status


async def _show_details(query, db_cfg, item_id: int) -> None:
    sm = kb_review_service.get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one_or_none()
    if item is None:
        await query.message.reply_text("Stavka ne postoji.")
        return
    conf = f"{item.confidence:.2f}" if item.confidence is not None else "-"
    gate = item.quality_gate_result or "-"
    gate_score = f"{item.quality_gate_score:.2f}" if item.quality_gate_score is not None else "-"
    created = item.created_at.isoformat() if item.created_at else "-"
    text = "\n".join([
        f"\U0001F4CB Detalji #{item.id}",
        f"Bot: {item.bot_id}",
        f"Pitanje: {item.question_text}",
        f"Odgovor: {item.generated_answer or '-'}",
        f"Intent: {item.intent} | jezik: {item.language}",
        f"Confidence: {conf}",
        f"Quality gate: {gate} (score {gate_score})",
        f"SLA: {get_sla_status(item.review_sla_due)}",
        f"Status: {item.status}",
        f"Kreirano: {created}",
    ])
    await query.message.reply_text(text, reply_markup=_kb_keyboard(item.id))


async def _show_page(query, context, db_cfg, page: int) -> None:
    filt = context.user_data.get("kb_review_filter") or {}
    status = filt.get("status", "review")
    bot_id = filt.get("bot_id")
    limit = filt.get("limit", 10)
    items, total = await _fetch_review_queue(db_cfg, status, bot_id, limit, page)
    text, count = format_review_queue(items)
    if count == 0:
        await query.edit_message_text("Nema stavki za pregled.")
        return
    total_pages = max(1, (total + limit - 1) // limit)
    text = f"{text}\nStrana {page} od {total_pages}"
    await query.edit_message_text(text, reply_markup=_kb_keyboard(items[0]["item_id"], page, total_pages))


async def cmd_kb_review(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not _is_owner(update, context):
        await update.message.reply_text("Nisi vlasnik.")
        return
    status, bot_id, limit, page = _parse_kb_review_args(context.args)
    db_cfg = context.application.bot_data.get("db_cfg")
    try:
        items, total = await _fetch_review_queue(db_cfg, status, bot_id, limit, page)
    except Exception:
        logger.exception("fetch review queue failed")
        await update.message.reply_text("\u26a0\ufe0f Gre\u0161ka pri u\u010ditavanju review queue.")
        return
    if context.user_data:
        context.user_data["kb_review_filter"] = {
            "status": status, "bot_id": bot_id, "limit": limit,
        }
    text, count = format_review_queue(items)
    if count == 0:
        await update.message.reply_text("Nema stavki za pregled.")
        return
    total_pages = max(1, (total + limit - 1) // limit)
    if total_pages > 1:
        text = f"{text}\nStrana {page} od {total_pages}"
    await update.message.reply_text(
        text, reply_markup=_kb_keyboard(items[0]["item_id"], page, total_pages)
    )


async def kb_review_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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
