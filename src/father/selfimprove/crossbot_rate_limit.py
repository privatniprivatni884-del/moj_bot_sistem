"""Per-bot/per-template propagation rate limiting (SI-4-v2 §3.10)."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from sqlalchemy import select
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import CrossBotRateLimitState

__all__ = ["acquire_slot"]


def _per_bot_day() -> int:
    return int(os.environ.get("CROSS_BOT_RATE_PER_BOT_DAY", "50"))


def _template_day() -> int:
    return int(os.environ.get("CROSS_BOT_RATE_TEMPLATE_DAY", "200"))


def _window_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


async def acquire_slot(db_cfg, bot_id: str, template: str) -> bool:
    sm = get_sessionmaker(db_cfg)
    ws = _window_start()
    async with sm() as session:
        state = (await session.execute(
            select(CrossBotRateLimitState).where(
                CrossBotRateLimitState.bot_id == bot_id,
                CrossBotRateLimitState.template == template,
                CrossBotRateLimitState.window_start == ws,
            )
        )).scalar_one_or_none()
        count = state.operations_count if state else 0
        if count >= _per_bot_day():
            return False
        if state is None:
            session.add(CrossBotRateLimitState(
                bot_id=bot_id, template=template, window_start=ws,
                operations_count=1, last_operation_at=datetime.now(timezone.utc),
            ))
        else:
            state.operations_count = count + 1
            state.last_operation_at = datetime.now(timezone.utc)
        await session.commit()
        return True
