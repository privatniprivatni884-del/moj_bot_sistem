"""Proactive KB human review flow + daily digest."""

from __future__ import annotations

import logging

from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.father.selfimprove.crossbot_review import build_cross_bot_digest
from src.father.selfimprove.proactive_kb import _get_owner_by_bot_id
from src.models.child import KnowledgeBase
from src.models.father import ProactiveKBQueue

logger = logging.getLogger(__name__)

__all__ = ["review_approve", "review_reject", "build_digest", "_get_review_item", "format_review_queue"]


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
