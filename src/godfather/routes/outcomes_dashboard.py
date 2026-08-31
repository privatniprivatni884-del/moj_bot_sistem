from __future__ import annotations

import logging

import aiohttp_jinja2
from aiohttp import web

from src.father.selfimprove.metrics import (
    get_cost_overview,
    get_cost_summary,
    get_experiment_context,
    get_outcome_measurements,
    get_outcomes_summary,
    get_outcomes_trending,
)
from src.godfather.auth import require_web_session

logger = logging.getLogger(__name__)


@require_web_session
@aiohttp_jinja2.template("outcomes_overview_partial.html")
async def handle_outcomes_overview(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        summary = await get_outcomes_summary(bot_id)
        recent = await get_outcome_measurements(bot_id, limit=20)
    except Exception:
        logger.exception("Outcome overview failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "summary": summary, "recent": recent}


@require_web_session
@aiohttp_jinja2.template("outcomes_trending_partial.html")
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
    return {"bot_id": bot_id, "days": days, "data": data}


@require_web_session
@aiohttp_jinja2.template("outcomes_cost_partial.html")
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
        logger.exception("Cost overview failed")
        raise web.HTTPInternalServerError()
    return {"days": days, "cost": cost, "cost_summary": cost_summary, "bot_id": bot_id}


@require_web_session
@aiohttp_jinja2.template("outcomes_experiments_partial.html")
async def handle_outcomes_experiments(request: web.Request):
    try:
        window_days = int(request.query.get("window_days", 7))
    except ValueError:
        window_days = 7
    try:
        experiments = await get_experiment_context(window_days=window_days)
    except Exception:
        logger.exception("Experiment context failed")
        raise web.HTTPInternalServerError()
    return {"window_days": window_days, "experiments": experiments}


@require_web_session
@aiohttp_jinja2.template("outcomes_dashboard.html")
async def handle_outcomes_dashboard(request: web.Request):
    bot_id = request.match_info["bot_id"]
    return {"bot_id": bot_id}


outcome_routes = web.RouteTableDef()


@outcome_routes.get("/dashboard/outcomes/{bot_id}")
async def _shell(request: web.Request) -> web.Response:
    return await handle_outcomes_dashboard(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/overview")
async def _overview(request: web.Request) -> web.Response:
    return await handle_outcomes_overview(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/trending")
async def _trending(request: web.Request) -> web.Response:
    return await handle_outcomes_trending(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/cost")
async def _cost(request: web.Request) -> web.Response:
    return await handle_outcomes_cost(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/experiments")
async def _experiments(request: web.Request) -> web.Response:
    return await handle_outcomes_experiments(request)
