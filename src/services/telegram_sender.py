from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from aiohttp import ClientSession
from sqlalchemy import select

from src.database import get_sessionmaker
from src.models.father import AiInsight

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot"


async def send_telegram(token: str, owner_id: int, text: str) -> bool:
    url = f"{TELEGRAM_API}{token}/sendMessage"
    try:
        async with ClientSession() as cs:
            async with cs.post(
                url,
                json={"chat_id": owner_id, "text": text, "parse_mode": "Markdown"},
                timeout=10,
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.error("Telegram send failed: %s", body)
                    return False
                return True
    except Exception as exc:
        logger.exception("Telegram API error for owner %s: %s", owner_id, exc)
        return False


async def recent_insight_sent(
    db_cfg, bot_id: str, insight_type: str, hours: int
) -> bool:
    sm = get_sessionmaker(db_cfg)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    async with sm() as session:
        result = await session.execute(
            select(AiInsight.id)
            .where(
                AiInsight.bot_id == bot_id,
                AiInsight.insight_type == insight_type,
                AiInsight.created_at >= cutoff,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None
