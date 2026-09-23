"""Proactive KB human review flow + daily digest + SLA tracking and assignment."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.father.selfimprove.crossbot_review import build_cross_bot_digest
from src.father.selfimprove.proactive_kb import _get_owner_by_bot_id
from src.models.child import KnowledgeBase, Owner
from src.models.father import KBReviewAudit, KBReviewConfig, ProactiveKBQueue

logger = logging.getLogger(__name__)

__all__ = [
    "review_approve",
    "review_reject",
    "build_digest",
    "_get_review_item",
    "format_review_queue",
    "get_sla_status",
    "assign_reviewer",
    "mark_review_started",
    "complete_review",
    "log_review_action",
    "compute_review_diff",
]


def format_review_queue(items: list[dict]) -> tuple[str, int]:
    """Render review queue items as a Telegram message. Returns (text, count)."""
    if not items:
        return "Nema stavki za pregled.", 0
    lines = [f"\U0001F4CB Review Queue ({len(items)} stavki)\n"]
    for it in items:
        lines.append(
            f"{it['item_id']}. {it.get('bot_id', '?')} | \"{it.get('question', '')}\" | "
            f"{it.get('intent', '')} | conf {it.get('confidence', 0.0):.2f}\n"
            f"   \U0001F4AC {it.get('generated_answer', '')}"
        )
    return "\n".join(lines), len(items)


def _get_sla_hours() -> int:
    return int(os.environ.get("PROACTIVE_KB_REVIEW_SLA_HOURS", "24"))


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_sla_status(due: datetime | None, sla_hours: int | None = None) -> str:
    """Classify review SLA status -> "green" | "yellow" | "red" | "expired"."""
    if due is None:
        return "green"
    total = sla_hours if sla_hours is not None else _get_sla_hours()
    remaining = _as_utc(due) - datetime.now(timezone.utc)
    if remaining >= timedelta(hours=total * 0.25):
        return "green"
    if remaining >= timedelta(0):
        return "yellow"
    if remaining >= -timedelta(hours=total):
        return "red"
    return "expired"


async def assign_reviewer(bot_id: str, session) -> Owner | None:
    """Pick the least-loaded Owner reviewer for a bot review queue."""
    cfg = (await session.execute(
        select(KBReviewConfig).where(KBReviewConfig.bot_id == bot_id)
    )).scalar_one_or_none()
    reviewer_ids = list(cfg.reviewer_ids or []) if cfg else []
    if not reviewer_ids:
        owner = await _get_owner_by_bot_id(bot_id, session)
        if owner is None:
            return None
        reviewer_ids = [owner.id]
    owners = (await session.execute(
        select(Owner).where(Owner.id.in_(reviewer_ids))
    )).scalars().all()
    if not owners:
        return None
    loads = {o.id: 0 for o in owners}
    open_items = (await session.execute(
        select(ProactiveKBQueue).where(
            ProactiveKBQueue.status == "review",
            ProactiveKBQueue.review_assignee_id.in_(reviewer_ids),
        )
    )).scalars().all()
    for item in open_items:
        if item.review_assignee_id in loads:
            loads[item.review_assignee_id] += 1
    return min(owners, key=lambda o: (loads[o.id], o.id))


def mark_review_started(item: ProactiveKBQueue, assignee: Owner | None = None) -> ProactiveKBQueue:
    """Set review assignee + started_at on a review item."""
    if assignee is not None:
        item.review_assignee_id = assignee.id
    if item.review_started_at is None:
        item.review_started_at = datetime.now(timezone.utc)
    return item


def compute_review_diff(old_answer: str | None, new_answer: str | None, action: str) -> dict:
    """Build the custom review diff dict ({"old", "new", "action"}) for API presentation."""
    return {"old": old_answer, "new": new_answer, "action": action}


def log_review_action(
    queue_entry_id: int,
    reviewer_id: int | None,
    action: str,
    *,
    old_answer: str | None = None,
    new_answer: str | None = None,
    comment: str | None = None,
    session,
) -> None:
    """Record a review action + answer diff into the KB review audit trail."""
    session.add(KBReviewAudit(
        queue_entry_id=queue_entry_id,
        reviewer_id=reviewer_id,
        action=action,
        old_values={"answer": old_answer} if old_answer is not None else None,
        new_values={"answer": new_answer} if new_answer is not None else None,
        comment=comment,
    ))


def complete_review(
    item: ProactiveKBQueue,
    decision: str,
    *,
    session=None,
    old_answer: str | None = None,
    new_answer: str | None = None,
    comment: str | None = None,
    reviewer_id: int | None = None,
) -> ProactiveKBQueue:
    """Record review decision + completion timestamp on a review item."""
    item.review_decision = decision
    item.review_completed_at = datetime.now(timezone.utc)
    if session is not None and new_answer is not None:
        log_review_action(
            item.id,
            reviewer_id if reviewer_id is not None else item.review_assignee_id,
            decision.upper(),
            old_answer=old_answer if old_answer is not None else (item.generated_answer or ""),
            new_answer=new_answer,
            comment=comment,
            session=session,
        )
    return item


async def _get_review_item(db_cfg, item_id: int, session=None):
    if session is not None:
        return (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one_or_none()
    sm = get_sessionmaker(db_cfg)
    async with sm() as s:
        return (await s.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one_or_none()


async def review_approve(db_cfg, item_id: int, edited_answer: str | None = None, reviewer: str = "owner") -> str:
    """Approve a review item -> write KB, mark approved."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one()
        if item.status != "review":
            return item.status
        answer = edited_answer or item.generated_answer or ""
        owner = await _get_owner_by_bot_id(item.bot_id, session)
        if owner and answer:
            session.add(KnowledgeBase(
                owner_id=owner.id, question=item.question_text, answer=answer,
                answered=True, proactive_source=True, confidence=item.confidence,
                template=item.template, source_question_id=item.id,
            ))
            await session.commit()
        item.status = "approved"
        item.reviewed_by = reviewer
        item.reviewed_at = func.now()
        await session.commit()
        return "approved"


async def review_reject(db_cfg, item_id: int, reviewer: str = "owner") -> str:
    """Reject a review item -> no KB write, mark rejected."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.id == item_id)
        )).scalar_one()
        item.status = "rejected"
        item.reviewed_by = reviewer
        item.reviewed_at = func.now()
        await session.commit()
        return "rejected"


async def build_digest(db_cfg) -> dict:
    """Build daily digest payload of review items + stats (unified SI-3 + SI-4)."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # SI-3 proactive KB review queue
        pending = (await session.execute(
            select(ProactiveKBQueue)
            .where(ProactiveKBQueue.status == "review")
            .order_by(ProactiveKBQueue.confidence.desc(), ProactiveKBQueue.created_at)
        )).scalars().all()

        stats = {}
        for st in ("auto_written", "review", "approved", "rejected", "failed"):
            cnt = (await session.execute(
                select(func.count()).select_from(ProactiveKBQueue).where(ProactiveKBQueue.status == st)
            )).scalar_one()
            stats[st] = cnt
        stats["review_pending"] = stats.get("review", 0)

        review_queue = [
            {
                "item_id": i.id, "bot_id": i.bot_id, "question": i.question_text,
                "intent": i.intent, "language": i.language, "confidence": i.confidence,
                "generated_answer": i.generated_answer, "template": i.template,
                "created_at": i.created_at.isoformat() if i.created_at else None,
            }
            for i in pending
        ]

    # SI-4 cross-bot review queue (unified digest)
    cross_bot = await build_cross_bot_digest(db_cfg, session=session)

    return {"stats": stats, "review_queue": review_queue, "cross_bot_review_queue": cross_bot.get("cross_bot_review_queue", [])}
