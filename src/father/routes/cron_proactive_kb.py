"""Cron endpoint for proactive KB processing."""

from __future__ import annotations

import logging

from aiohttp import web

from src.father.selfimprove.proactive_kb import process_proactive_kb_queue

logger = logging.getLogger(__name__)


async def cron_proactive_kb(request: web.Request) -> web.Response:
    """Cron endpoint to process proactive KB queue.

    Called by scheduler daily at 03:00 UTC.
    """
    app = request.app
    if not app.get("proactive_kb_enabled", True):
        return web.json_response({"status": "disabled"}, status=200)

    db_cfg = app["db_cfg"]
    try:
        stats = await process_proactive_kb_queue(db_cfg=db_cfg)
        logger.info("Proactive KB cron completed: %s", stats)
        return web.json_response({"status": "ok", "stats": stats})
    except Exception as e:
        logger.exception("Proactive KB cron failed")
        return web.json_response({"status": "error", "error": str(e)}, status=500)
