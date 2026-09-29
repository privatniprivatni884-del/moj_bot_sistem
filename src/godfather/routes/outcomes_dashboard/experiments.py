"""Outcomes experiments, bandit, sequential, export handlers."""

from __future__ import annotations

import logging

import aiohttp_jinja2
from aiohttp import web

from src.father.selfimprove.metrics import get_experiment_context
from src.godfather.auth import require_web_session
from src.godfather.services import (
    conclude_experiment_web,
    create_experiment_web,
    export_bandit_csv,
    export_experiments_csv,
    export_guardrails_csv,
    export_sequential_csv,
    get_bandit_visualization,
    get_sequential_visualization,
    pause_experiment_web,
    start_experiment_web,
)

logger = logging.getLogger(__name__)


@require_web_session
@aiohttp_jinja2.template("outcomes_experiments_partial.html")
async def handle_outcomes_experiments(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        _window_days = int(request.query.get("window_days", 7))
    except ValueError:
        _window_days = 7
    try:
        experiments = await get_experiment_context(bot_id)
    except Exception:
        logger.exception("Outcome experiments failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "experiments": experiments}


@require_web_session
@aiohttp_jinja2.template("bandit_partial.html")
async def handle_outcomes_bandit(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        data = await get_bandit_visualization(bot_id)
    except Exception:
        logger.exception("Bandit visualization failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "data": data}


@require_web_session
@aiohttp_jinja2.template("sequential_partial.html")
async def handle_outcomes_sequential(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        data = await get_sequential_visualization(bot_id)
    except Exception:
        logger.exception("Sequential visualization failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "data": data}


@require_web_session
async def handle_create_experiment(request: web.Request):
    data = await request.json()
    return await create_experiment_web(request.app["db_cfg"], data)


@require_web_session
async def handle_start_experiment(request: web.Request):
    exp_id = int(request.match_info["id"])
    return await start_experiment_web(request.app["db_cfg"], exp_id)


@require_web_session
async def handle_pause_experiment(request: web.Request):
    exp_id = int(request.match_info["id"])
    return await pause_experiment_web(request.app["db_cfg"], exp_id)


@require_web_session
async def handle_conclude_experiment(request: web.Request):
    exp_id = int(request.match_info["id"])
    return await conclude_experiment_web(request.app["db_cfg"], exp_id)


@require_web_session
async def handle_export(request: web.Request):
    etype = request.match_info["etype"]
    if etype == "bandit":
        return await export_bandit_csv(request.app["db_cfg"])
    elif etype == "experiments":
        return await export_experiments_csv(request.app["db_cfg"])
    elif etype == "guardrails":
        return await export_guardrails_csv(request.app["db_cfg"])
    elif etype == "sequential":
        return await export_sequential_csv(request.app["db_cfg"])
    else:
        raise web.HTTPNotFound(text=f"Unknown export type: {etype}")
