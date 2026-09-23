from __future__ import annotations

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.kb_review import get_sla_status
from src.models.father import ProactiveKBQueue


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _queue_item_payload(item: ProactiveKBQueue) -> dict:
    return {
        "item_id": item.id,
        "bot_id": item.bot_id,
        "question_text": item.question_text,
        "intent": item.intent,
        "status": item.status,
        "confidence": item.confidence,
        "template": item.template,
        "quality_gate_result": item.quality_gate_result,
        "review_assignee_id": item.review_assignee_id,
        "review_sla_due": _iso(item.review_sla_due),
        "sla_status": get_sla_status(item.review_sla_due),
        "created_at": _iso(item.created_at),
    }


async def get_kb_queue_stats(db_cfg: DatabaseConfig) -> dict:
    """Queue stats (counts by status + SLA breakdown) for the KB review tab."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(ProactiveKBQueue.status, func.count()).group_by(ProactiveKBQueue.status)
            )
        ).all()
        sla_items = (
            await session.execute(
                select(ProactiveKBQueue).where(ProactiveKBQueue.review_sla_due.isnot(None))
            )
        ).scalars().all()
    counts = {status: count for status, count in rows}
    sla = {"green": 0, "yellow": 0, "red": 0, "expired": 0}
    for item in sla_items:
        key = get_sla_status(item.review_sla_due)
        sla[key] = sla.get(key, 0) + 1
    return {"counts": counts, "total": sum(counts.values()), "sla": sla}


async def get_kb_queue_items(
    db_cfg: DatabaseConfig,
    *,
    status: str | None = None,
    bot_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    """Queue rows for the KB review tab, ordered newest first."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        stmt = select(ProactiveKBQueue)
        if status:
            stmt = stmt.where(ProactiveKBQueue.status == status)
        if bot_id:
            stmt = stmt.where(ProactiveKBQueue.bot_id == bot_id)
        total = (
            await session.execute(select(func.count()).select_from(stmt.subquery()))
        ).scalar_one()
        items = (
            await session.execute(
                stmt.order_by(ProactiveKBQueue.created_at.desc()).limit(limit).offset(offset)
            )
        ).scalars().all()
    return [_queue_item_payload(i) for i in items], total


async def get_kb_queue_bots(db_cfg: DatabaseConfig) -> list[str]:
    """Distinct bot ids present in the KB review queue, for the filter dropdown."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (await session.execute(select(ProactiveKBQueue.bot_id).distinct())).scalars().all()
    return sorted(b for b in rows if b)
