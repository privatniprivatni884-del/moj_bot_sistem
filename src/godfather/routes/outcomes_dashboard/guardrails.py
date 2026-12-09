"""Outcomes guardrails, cross_template, kb_review handlers."""

from __future__ import annotations

import logging

import aiohttp_jinja2
from aiohttp import web

from src.father.selfimprove.metrics import get_cross_template_results
from src.godfather.auth import require_web_session
from src.godfather.services import (
    get_guardrail_history,
    get_kb_queue_bots,
    get_kb_queue_items,
    get_kb_queue_stats,
)

logger = logging.getLogger(__name__)


@require_web_session
@aiohttp_jinja2.template("guardrails_partial.html")
async def handle_outcomes_guardrails(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        history = await get_guardrail_history(bot_id)
    except Exception:
        logger.exception("Guardrail history failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "history": history}


@require_web_session
@aiohttp_jinja2.template("cross_template_partial.html")
async def handle_outcomes_cross_template(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        data = await get_cross_template_results_by_bot(bot_id, request.app.get("db_cfg"))
    except Exception:
        logger.exception("Cross template failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "data": data}


@require_web_session
@aiohttp_jinja2.template("kb_review_partial.html")
async def handle_outcomes_kb_review(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        bots = await get_kb_queue_bots(bot_id)
        items = await get_kb_queue_items(bot_id)
        stats = await get_kb_queue_stats(bot_id)
    except Exception:
        logger.exception("KB review failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "bots": bots, "items": items, "stats": stats}
