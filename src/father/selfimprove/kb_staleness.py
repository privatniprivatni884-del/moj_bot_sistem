"""KB staleness detection + price-change invalidation."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.proactive_kb import enqueue_proactive_kb
from src.models.child import KnowledgeBase
from src.models.father import FATHER_SCHEMA

logger = logging.getLogger(__name__)

__all__ = ["kb_staleness_check", "invalidate_on_price_change"]


def _validity_days() -> int:
    return int(os.environ.get("PROACTIVE_KB_KB_VALIDITY_DAYS", "365"))


async def kb_staleness_check(db_cfg: DatabaseConfig) -> dict:
    """Re-queue stale KB answers (expired or never verified recently)."""
    sm = get_sessionmaker(db_cfg)
    # Use naive UTC for comparison since DB stores naive datetimes
    cutoff_valid = datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff_verified = cutoff_valid - timedelta(days=_validity_days())
    requeued = 0
    async with sm() as session:
        stale = (await session.execute(
            select(KnowledgeBase).where(KnowledgeBase.answered.is_(True))
        )).scalars().all()
        for kb in stale:
            expired = kb.valid_until is not None and kb.valid_until < cutoff_valid
            unverified = kb.last_verified_at is None or kb.last_verified_at < cutoff_verified
            if expired or unverified:
                kb.answered = False  # [SI-4-v2 bug fix] stop serving stale answer
                kb.last_verified_at = None
                # KnowledgeBase doesn't have language field, default to "sr"
                # skip_duplicate_check=True because we want to re-queue stale items even if they exist in KB
                await enqueue_proactive_kb(
                    "bot-1", kb.question, "other", "sr", 999, db_cfg, skip_duplicate_check=True
                )
                requeued += 1
        await session.commit()
    return {"requeued": requeued}


async def invalidate_on_price_change(
    db_cfg: DatabaseConfig, owner_id: int, service_name: str, new_price: float
) -> int:
    """Invalidate KB answers referencing a service whose price changed."""
    sm = get_sessionmaker(db_cfg)
    invalidated = 0
    async with sm() as session:
        kbs = (await session.execute(
            select(KnowledgeBase).where(
                KnowledgeBase.owner_id == owner_id,
                KnowledgeBase.answered.is_(True),
            )
        )).scalars().all()
        service_lower = service_name.lower()
        for kb in kbs:
            if service_lower in kb.answer.lower() or service_lower in kb.question.lower():
                kb.answered = False
                kb.last_verified_at = None
                # KnowledgeBase doesn't have language field, default to "sr"
                # skip_duplicate_check=True because we want to re-queue invalidated items
                await enqueue_proactive_kb(
                    "bot-1", kb.question, "price", "sr", 999, db_cfg, skip_duplicate_check=True
                )
                invalidated += 1
        await session.commit()
    return invalidated
