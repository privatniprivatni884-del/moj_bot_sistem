"""TTL expiry, per-bot config reader, and retry backoff helpers for proactive KB."""

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import ProactiveKBConfig, ProactiveKBQueue


def _get_review_ttl_days() -> int:
    return int(os.environ.get("PROACTIVE_KB_REVIEW_TTL_DAYS", "7"))


def _get_max_retry_hours() -> int:
    return int(os.environ.get("PROACTIVE_KB_MAX_RETRY_HOURS", "24"))


def _next_retry_delta(retry_count: int) -> timedelta:
    return timedelta(hours=min(2 ** retry_count, _get_max_retry_hours()))


async def _get_bot_config(bot_id: str, session) -> dict:
    config = (await session.execute(
        select(ProactiveKBConfig).where(ProactiveKBConfig.bot_id == bot_id)
    )).scalar_one_or_none()
    if config and config.enabled:
        return dict(config.config or {})
    return {}


async def expire_old_reviews(db_cfg: DatabaseConfig, ttl_days: int | None = None) -> int:
    """Expire review items older than TTL -> failed. Returns count expired."""
    if ttl_days is None:
        ttl_days = _get_review_ttl_days()
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=ttl_days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            update(ProactiveKBQueue)
            .where(ProactiveKBQueue.status == "review")
            .where(ProactiveKBQueue.created_at < cutoff)
            .values(status="failed", error_message="Review TTL expired", retry_count=3)
        )
        await session.commit()
        return result.rowcount or 0
