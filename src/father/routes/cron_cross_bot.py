"""Cron endpoint for cross-bot pattern mining."""

from __future__ import annotations

import logging

from aiohttp import web

from src.father.selfimprove.crossbot_mining import mine_patterns
from src.father.selfimprove.missing_service_detector import detect_missing_services

logger = logging.getLogger(__name__)


async def cron_cross_bot(request: web.Request) -> web.Response:
    """Cron endpoint to run cross-bot mining for all active templates.

    Called by scheduler daily.
    """
    if not request.app.get("cross_bot_enabled", False):
        return web.json_response({"status": "disabled"}, status=200)

    db_cfg = request.app["db_cfg"]
    try:
        stats = {"templates": 0, "patterns": 0, "missing_services": 0}
        picked = request.app.get("cross_bot_templates")  # optional list override
        from sqlalchemy import select

        from src.database import get_sessionmaker
        from src.models.father import BotRegistry

        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            templates = [
                t
                for (t,) in (
                    await session.execute(
                        select(BotRegistry.template)
                        .where(BotRegistry.is_active.is_(True))
                        .distinct()
                    )
                ).all()
            ]

        for template in templates:
            if picked and template not in picked:
                continue
            patterns = await mine_patterns(template, window_days=7, db_cfg=db_cfg)
            stats["templates"] += 1
            stats["patterns"] += len(patterns)
            stats["missing_services"] += len(
                await detect_missing_services(template, window_days=30, db_cfg=db_cfg)
            )

        logger.info("Cross-bot cron completed: %s", stats)
        return web.json_response({"status": "ok", "stats": stats})
    except Exception:
        logger.exception("Cross-bot cron failed")
        return web.json_response({"status": "error"}, status=500)
