"""Cross-bot approval workflow + unified digest (SI-4-v2 §3.2)."""
from __future__ import annotations

from sqlalchemy import select
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.crossbot_audit import write_audit
from src.models.father import CrossBotReviewQueue

__all__ = ["enqueue_for_review", "review_approve", "review_reject", "build_cross_bot_digest"]


async def enqueue_for_review(db_cfg, *, template, question_hash, question_text,
                             answer_text, intent, source_bot_id, confidence,
                             target_bots: list[str]) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        item = CrossBotReviewQueue(
            template=template, question_hash=question_hash,
            question_text=question_text, answer_text=answer_text, intent=intent,
            source_bot_id=source_bot_id, confidence=confidence,
            target_bots=target_bots, status="pending",
        )
        session.add(item)
        await session.commit()
        return item.id


async def review_approve(db_cfg, item_id, reviewer="godfather", edited_answer=None) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(CrossBotReviewQueue).where(CrossBotReviewQueue.id == item_id)
        )).scalar_one_or_none()
        if not item:
            raise ValueError(f"Review item {item_id} not found")
        if edited_answer is not None:
            item.status = "edited"
            item.edited_answer = edited_answer
        else:
            item.status = "approved"
        item.reviewed_by = reviewer
        from sqlalchemy import func
        item.reviewed_at = func.now()
        template = item.template
        await session.commit()
    await write_audit(actor_type=reviewer, actor_id=reviewer, action="review_approve",
                      entity_type="cross_bot_review", entity_id=item_id,
                      bot_id=None, template=template, reason="approved" if edited_answer is None else "edited",
                      db_cfg=None, session=None)
    return {"status": item.status, "item_id": item_id}


async def review_reject(db_cfg, item_id, reviewer="godfather", reason=None) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        item = (await session.execute(
            select(CrossBotReviewQueue).where(CrossBotReviewQueue.id == item_id)
        )).scalar_one_or_none()
        if not item:
            raise ValueError(f"Review item {item_id} not found")
        item.status = "rejected"
        item.reviewed_by = reviewer
        item.review_notes = reason
        from sqlalchemy import func
        item.reviewed_at = func.now()
        template = item.template
        await session.commit()
    await write_audit(actor_type=reviewer, actor_id=reviewer, action="review_reject",
                      entity_type="cross_bot_review", entity_id=item_id,
                      bot_id=None, template=template, reason=reason, db_cfg=None, session=None)
    return {"status": "rejected", "item_id": item_id}


async def build_cross_bot_digest(db_cfg, session=None) -> dict:
    if session is not None:
        async with session.begin():
            from sqlalchemy import select
            pending = (await session.execute(
                select(CrossBotReviewQueue).where(
                    CrossBotReviewQueue.status == "pending"
                ).order_by(CrossBotReviewQueue.created_at)
            )).scalars().all()
            return _build_digest_items(pending)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        from sqlalchemy import select
        pending = (await session.execute(
            select(CrossBotReviewQueue).where(
                CrossBotReviewQueue.status == "pending"
            ).order_by(CrossBotReviewQueue.created_at)
        )).scalars().all()
        return _build_digest_items(pending)


def _build_digest_items(pending) -> dict:
    items = []
    for item in pending:
        items.append({
            "item_id": item.id,
            "template": item.template,
            "source_bot": item.source_bot_id,
            "question": item.question_text,
            "answer": item.answer_text,
            "intent": item.intent,
            "confidence": item.confidence,
            "proposal": f"Propagate answer across {len(item.target_bots or [])} bots in template {item.template}",
            "target_bot_count": len(item.target_bots or []),
            "expires_at": item.expires_at.isoformat() if item.expires_at else None,
        })
    return {"cross_bot_review_queue": items}
