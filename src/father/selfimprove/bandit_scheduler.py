"""Bandit scheduler: persistence + cleanup (SI-5 v2 §3.12/6)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import delete

from src.models.father import BanditAllocationLog

__all__ = ["cron_bandit_persist", "cron_bandit_cleanup"]


async def cron_bandit_persist(app) -> None:
    """
    Flush dirty bandit states to DB.
    Called periodically (every 5 min) by cron.
    """
    # In a real implementation, we'd track dirty states in memory
    # For now, this is a no-op since we persist immediately in bandit_state.py
    pass


async def cron_bandit_cleanup(app) -> None:
    """
    Trim old allocation logs (>30 days).
    Called daily at 03:00 UTC by cron.
    """
    from src.database import get_sessionmaker
    cutoff = datetime.now() - timedelta(days=30)

    sm = get_sessionmaker(app["db_cfg"])
    async with sm() as session:
        stmt = delete(BanditAllocationLog).where(
            BanditAllocationLog.created_at < cutoff
        )
        await session.execute(stmt)
        await session.commit()
