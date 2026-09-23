from __future__ import annotations

import asyncio
import json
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
from src.godfather.services import (
    conclude_experiment_web,
    create_experiment_web,
    export_bandit_csv,
    export_experiments_csv,
    export_guardrails_csv,
    export_sequential_csv,
    get_bandit_visualization,
    get_cross_template_results,
    get_guardrail_history,
    get_kb_queue_bots,
    get_kb_queue_items,
    get_kb_queue_stats,
    get_sequential_visualization,
    pause_experiment_web,
    start_experiment_web,
)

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


@require_web_session
@aiohttp_jinja2.template("bandit_partial.html")
async def handle_outcomes_bandit(request: web.Request):
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    try:
        data = await get_bandit_visualization(bot_id, exp_id, request.app["db_cfg"])
    except Exception:
        logger.exception("Bandit visualization failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "exp_id": exp_id, "data": data}


@require_web_session
@aiohttp_jinja2.template("sequential_partial.html")
async def handle_outcomes_sequential(request: web.Request):
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    try:
        data = await get_sequential_visualization(bot_id, exp_id, request.app["db_cfg"])
    except Exception:
        logger.exception("Sequential visualization failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "exp_id": exp_id, "data": data}


@require_web_session
@aiohttp_jinja2.template("guardrails_partial.html")
async def handle_outcomes_guardrails(request: web.Request):
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    try:
        data = await get_guardrail_history(bot_id, exp_id, request.app["db_cfg"])
    except Exception:
        logger.exception("Guardrail history failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "exp_id": exp_id, "data": data}


@require_web_session
@aiohttp_jinja2.template("cross_template_partial.html")
async def handle_outcomes_cross_template(request: web.Request):
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    try:
        data = await get_cross_template_results(bot_id, exp_id, request.app["db_cfg"])
    except Exception:
        logger.exception("Cross-template results failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "exp_id": exp_id, "data": data}


@require_web_session
@aiohttp_jinja2.template("kb_review_partial.html")
async def handle_outcomes_kb_review(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        limit = min(int(request.query.get("limit", 50)), 200)
    except ValueError:
        limit = 50
    try:
        offset = max(int(request.query.get("offset", 0)), 0)
    except ValueError:
        offset = 0
    filter_status = request.query.get("status") or None
    filter_bot_id = request.query.get("bot_id") or None
    try:
        stats = await get_kb_queue_stats(request.app["db_cfg"])
        items, total = await get_kb_queue_items(
            request.app["db_cfg"],
            status=filter_status,
            bot_id=filter_bot_id,
            limit=limit,
            offset=offset,
        )
        bots = await get_kb_queue_bots(request.app["db_cfg"])
    except Exception:
        logger.exception("KB review failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    parts = [f"limit={limit}"]
    if filter_status:
        parts.append(f"status={filter_status}")
    if filter_bot_id:
        parts.append(f"bot_id={filter_bot_id}")
    return {
        "bot_id": bot_id,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "page_params": "&".join(parts),
        "stats": stats,
        "statuses": ["pending", "processing", "review", "approved", "rejected", "failed", "dead_letter", "auto_written"],
        "bots": bots,
        "filter_status": filter_status,
        "filter_bot_id": filter_bot_id,
    }


@require_web_session
@aiohttp_jinja2.template("create_partial.html")
async def handle_create_experiment_form(request: web.Request):
    return {}


@require_web_session
async def handle_create_experiment(request: web.Request) -> web.Response:
    data = await request.post()
    required = ["name", "template", "variant_type"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return await aiohttp_jinja2.render_template_async(
            "create_partial.html", request, {"error": f"Missing required fields: {', '.join(missing)}"}
        )
    exp = await create_experiment_web(request.app["db_cfg"], dict(data), "web_user")
    return await aiohttp_jinja2.render_template_async(
        "create_partial.html", request, {"success": f"Experiment created with ID: {exp.id}"}
    )


@require_web_session
async def handle_start_experiment(request: web.Request) -> web.Response:
    exp_id = int(request.match_info["id"])
    await start_experiment_web(request.app["db_cfg"], exp_id, "web_user")
    return web.json_response({"ok": True})


@require_web_session
async def handle_pause_experiment(request: web.Request) -> web.Response:
    exp_id = int(request.match_info["id"])
    await pause_experiment_web(request.app["db_cfg"], exp_id, "web_user")
    return web.json_response({"ok": True})


@require_web_session
async def handle_conclude_experiment(request: web.Request) -> web.Response:
    data = await request.post()
    exp_id = int(request.match_info["id"])
    winner_id = int(data.get("winner_variant_id"))
    await conclude_experiment_web(request.app["db_cfg"], exp_id, winner_id, "web_user")
    return web.json_response({"ok": True})


@require_web_session
async def handle_export(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    etype = request.match_info["etype"]
    exp_id = int(request.query.get("exp_id", "0"))

    if etype == "experiments":
        csv_data = await export_experiments_csv(bot_id, request.app["db_cfg"])
        filename = f"experiments_{bot_id}.csv"
    elif etype == "bandit":
        if not exp_id:
            raise web.HTTPBadRequest(text="exp_id required for bandit export")
        csv_data = await export_bandit_csv(exp_id, request.app["db_cfg"])
        filename = f"bandit_{bot_id}_exp{exp_id}.csv"
    elif etype == "sequential":
        if not exp_id:
            raise web.HTTPBadRequest(text="exp_id required for sequential export")
        csv_data = await export_sequential_csv(exp_id, request.app["db_cfg"])
        filename = f"sequential_{bot_id}_exp{exp_id}.csv"
    elif etype == "guardrails":
        if not exp_id:
            raise web.HTTPBadRequest(text="exp_id required for guardrails export")
        csv_data = await export_guardrails_csv(exp_id, request.app["db_cfg"])
        filename = f"guardrails_{bot_id}_exp{exp_id}.csv"
    else:
        raise web.HTTPBadRequest(text=f"Unknown export type: {etype}")

    return web.Response(
        text=csv_data,
        content_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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


@outcome_routes.get("/dashboard/outcomes/{bot_id}/bandit")
async def _bandit(request: web.Request) -> web.Response:
    return await handle_outcomes_bandit(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/sequential")
async def _sequential(request: web.Request) -> web.Response:
    return await handle_outcomes_sequential(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/guardrails")
async def _guardrails(request: web.Request) -> web.Response:
    return await handle_outcomes_guardrails(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/cross-template")
async def _cross_template(request: web.Request) -> web.Response:
    return await handle_outcomes_cross_template(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/kb-review")
async def _kb_review(request: web.Request) -> web.Response:
    return await handle_outcomes_kb_review(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/create")
async def _create_form(request: web.Request) -> web.Response:
    return await handle_create_experiment_form(request)


@outcome_routes.post("/dashboard/experiments/create")
async def _create_experiment(request: web.Request) -> web.Response:
    return await handle_create_experiment(request)


@outcome_routes.post("/dashboard/experiments/{id}/start")
async def _start_experiment(request: web.Request) -> web.Response:
    return await handle_start_experiment(request)


@outcome_routes.post("/dashboard/experiments/{id}/pause")
async def _pause_experiment(request: web.Request) -> web.Response:
    return await handle_pause_experiment(request)


@outcome_routes.post("/dashboard/experiments/{id}/conclude")
async def _conclude_experiment(request: web.Request) -> web.Response:
    return await handle_conclude_experiment(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/export/{etype}")
async def _export(request: web.Request) -> web.Response:
    return await handle_export(request)


@require_web_session
async def handle_outcomes_sse(request: web.Request) -> web.StreamResponse:
    """SSE stream for real-time experiment events (bandit, sequential, guardrails)."""
    bot_id = request.match_info["bot_id"]

    from src.godfather.services import get_experiment_events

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
                events = await get_experiment_events("", last_state, request.app["db_cfg"])
                for event in events:
                    await response.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())
            except Exception as e:
                logger.warning("SSE event poll error: %s", e)
            await asyncio.sleep(10)  # Poll every 10 seconds
    except asyncio.CancelledError:
        pass
    except Exception as e:
        logger.exception("SSE stream error for bot %s: %s", bot_id, e)
    finally:
        # Clean up if needed
        pass


@outcome_routes.get("/dashboard/outcomes/{bot_id}/sse")
async def handle_outcomes_sse_route(request: web.Request) -> web.StreamResponse:
    return await handle_outcomes_sse(request)

