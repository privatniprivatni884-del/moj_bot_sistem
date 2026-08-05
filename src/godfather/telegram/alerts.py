from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.godfather.telegram.formatters import (
    format_feature_request_alert,
    format_silent_alert,
)
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)


async def check_silent_fathers(app) -> None:
    db_cfg = app.get("db_cfg")
    bot = app.get("_telegram_bot")
    owner_id = app.get("_owner_id")
    if not db_cfg or not bot or not owner_id:
        return

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.is_active.is_(True),
                FatherRegistry.last_report_at.isnot(None),
                FatherRegistry.last_report_at < cutoff,
            )
        )
        silent = result.scalars().all()

    if silent:
        msg = format_silent_alert(
            [
                {"father_id": f.father_id, "last_report_at": str(f.last_report_at or "-")}
                for f in silent
            ]
        )
        await bot.send_message(chat_id=owner_id, text=msg, parse_mode="Markdown")


async def notify_feature_request(app, feature: dict) -> None:
    bot = app.get("_telegram_bot")
    owner_id = app.get("_owner_id")
    if not bot or not owner_id:
        return

    msg = format_feature_request_alert(feature)
    await bot.send_message(chat_id=owner_id, text=msg, parse_mode="Markdown")
