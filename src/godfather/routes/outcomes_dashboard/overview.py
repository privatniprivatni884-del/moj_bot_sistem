"""Outcomes overview, trending, cost handlers."""

from __future__ import annotations

import asyncio
import json
import logging

import aiohttp_jinja2
from aiohttp import web

from src.father.selfimprove.metrics import (
    get_cost_overview,
    get_cost_summary,
    get_outcome_measurements,
    get_outcomes_summary,
    get_outcomes_trending,
)
from src.godfather.auth import require_web_session

logger = logging.getLogger(__name__)

outcome_routes = web.RouteTableDef()


@require_web_session
@outcome_routes.get("/dashboard/outcomes/{bot_id}")
async def handle_outcomes_overview(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        summary = await get_outcomes_summary(bot_id)
        recent = await get_outcome_measurements(bot_id, limit=20)
    except Exception:
        logger.exception("Outcome overview failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return aiohttp_jinja2.render_template(
        "outcomes_overview_partial.html", request,
        {"bot_id": bot_id, "summary": summary, "recent": recent},
    )


@require_web_session
@outcome_routes.get("/dashboard/outcomes/{bot_id}/overview")
async def handle_outcomes_overview_detail(request: web.Request):
    return await handle_outcomes_overview(request)


@require_web_session
@outcome_routes.get("/dashboard/outcomes/{bot_id}/trending")
async def handle_outcomes_trending(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        days = 30
    try:
        data = await get_outcomes_trending(bot_id, days=days)
    except Exception:
        logger.exception("Outcome trending failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return aiohttp_jinja2.render_template(
        "outcomes_trending_partial.html", request,
        {"bot_id": bot_id, "days": days, "data": data},
    )


@require_web_session
@outcome_routes.get("/dashboard/outcomes/{bot_id}/cost")
async def handle_outcomes_cost(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        days = 30
    try:
        cost = await get_cost_overview(days=days)
        cost_summary = await get_cost_summary(bot_id=bot_id, days=days)
    except Exception:
        logger.exception("Outcome cost failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return aiohttp_jinja2.render_template(
        "outcomes_cost_partial.html", request,
        {"bot_id": bot_id, "days": days, "cost": cost, "cost_summary": cost_summary},
    )


@require_web_session
@outcome_routes.get("/dashboard/outcomes/{bot_id}/experiments")
async def handle_outcomes_experiments(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        _window_days = int(request.query.get("window_days", 7))
    except ValueError:
        _window_days = 7
    try:
        from src.father.selfimprove.metrics import get_experiment_context
        experiments = await get_experiment_context(bot_id)
    except Exception:
        logger.exception("Outcome experiments failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return aiohttp_jinja2.render_template(
        "outcomes_experiments_partial.html", request,
        {"bot_id": bot_id, "experiments": experiments},
    )


@require_web_session
@outcome_routes.get("/dashboard/outcomes/{bot_id}/sse")
async def handle_outcomes_sse(request: web.Request) -> web.StreamResponse:
    """SSE stream for real-time experiment events (bandit, sequential, guardrails)."""
    bot_id = request.match_info["bot_id"]

    response = web.StreamResponse()
    response.headers["Content-Type"] = "text/event-stream"
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Connection"] = "keep-alive"
    response.headers["Retry-After"] = "10000"
    await response.prepare(request)

    try:
        last_state = {"bandit": {}, "sequential": {}, "guardrails": {}}
        while True:
            try:
                from src.godfather.services import get_experiment_events
                events = await get_experiment_events(bot_id, last_state, request.app["db_cfg"])
                for event in events:
                    await response.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            except Exception as e:
                logger.warning("SSE event poll error: %s", e)
            await asyncio.sleep(10)
    except asyncio.CancelledError:
        pass
    except Exception as e:
        logger.exception("SSE stream error for bot %s: %s", bot_id, e)
    finally:
        pass
