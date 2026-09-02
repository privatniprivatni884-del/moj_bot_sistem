"""Bandit scheduler: persistence + cleanup (SI-5 v2 §3.12/6)."""
from __future__ import annotations

from datetime import datetime, timedelta
from sqlalchemy import select, delete
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import BanditState, BanditAllocationLog

__all__ = ["cron_bandit_persist", "cron_bandit_cleanup"]


async def cron_bandit_persist(app) -> None:
    """
    Flush dirty bandit states to DB.
    Called periodically (every 5 min) by cron.
    """
    # In a real implementation, we'd track dirty states in memory
    # For now, this is a no-op since we persist immediately in bandit_state.py
    pass


async def cron_bandit_cleanup(session) -> None:
    """
    Trim old allocation logs (>30 days).
    Called daily at 03:00 UTC by cron.
    """
    cutoff = datetime.now() - timedelta(days=30)
    
    from sqlalchemy import delete
    from src.models.father import BanditAllocationLog
    
    # Use the provided session directly
    stmt = delete(BanditAllocationLog).where(
        BanditAllocationLog.created_at < datetime.now() - timedelta(days=30)
    )
    await session.execute(stmt)
    await session.commit()
