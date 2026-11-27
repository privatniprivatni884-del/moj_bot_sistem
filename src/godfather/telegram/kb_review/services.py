"""Business logic services for KB review."""

import datetime as _dt
import logging
import os

from sqlalchemy import func, select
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
from src.models.child import KnowledgeBase, Owner
from src.models.father import ProactiveKBQueue

from .keyboards import _kb_keyboard
from .utils import _digest_text_for

logger = logging.getLogger(__name__)


async def send_digest(application, db_cfg) -> int:
    """Send daily KB review digest to owner."""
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
    """Job wrapper for periodic digest sending."""
    try:
        app = context.application
        await send_digest(app, app.bot_data.get("db_cfg"))
    except Exception:
        logger.exception("Periodic KB digest failed")


def register_jobs(application) -> None:
    """Register periodic KB digest job if enabled."""
    if os.environ.get("KB_DIGEST_ENABLED", "false").lower() == "true":
        application.job_queue.run_daily(
            send_digest_job, time=_dt.time(hour=6, minute=0)
        )


async def _fetch_review_queue(
    db_cfg, status: str, bot_id: str | None, limit: int, page: int
) -> tuple[list[dict], int]:
    """Fetch paginated review queue items."""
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
    from .utils import _queue_item_dict
    return [_queue_item_dict(i) for i in rows], total


async def _review_decision(
    db_cfg,
    item_id: int,
    decision: str,
    *,
    edited_answer: str | None = None,
    reviewer_tg_id: int | None = None,
) -> str:
    """Process a review decision (approve/reject/requeue/edit)."""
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
    """Show detailed view of a review item."""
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
    if query.message:
        await query.message.reply_text(text, reply_markup=_kb_keyboard(item.id))  # type: ignore[attr-defined]


async def _show_page(query, context, db_cfg, page: int) -> None:
    """Show a specific page of the review queue."""
    if not context.user_data:
        return
    filt = context.user_data.get("kb_review_filter") or {}
    status = filt.get("status", "review")
    bot_id = filt.get("bot_id")
    limit = filt.get("limit", 10)
    items, total = await _fetch_review_queue(db_cfg, status, bot_id, limit, page)
    text, count = format_review_queue(items)
    if count == 0:
        if query.message:
            await query.edit_message_text("Nema stavki za pregled.")
        return
    total_pages = max(1, (total + limit - 1) // limit)
    text = f"{text}\nStrana {page} od {total_pages}"
    if query.message:
        await query.edit_message_text(text, reply_markup=_kb_keyboard(items[0]["item_id"], page, total_pages))


__all__ = [
    "register_jobs",
    "send_digest",
    "send_digest_job",
    "_fetch_review_queue",
    "_review_decision",
    "_show_details",
    "_show_page",
]
