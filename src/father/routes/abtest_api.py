"""REST API for A/B experiment lifecycle management."""

from __future__ import annotations

from typing import Any

from aiohttp import web

from src.father.routes import (
    abtest_power_api,  # noqa: F401 (registers /api/experiments/* routes)
    routes,
)
from src.father.routes.abtest_common import _parse_exp_id
from src.father.selfimprove.analysis import aggregate_results
from src.father.selfimprove.experiment import (
    conclude_experiment,
    create_experiment,
    get_experiment,
    list_experiments,
    pause_experiment,
    start_experiment,
)
from src.father.selfimprove.experiment_scheduler import (
    abtest_cron,  # noqa: F401 (re-exported for /cron/abtest)
)

__all__ = ["abtest_cron"]


def _experiment_dict(exp) -> dict[str, Any]:
    return {
        "id": exp.id,
        "name": exp.name,
        "description": exp.description,
        "status": exp.status,
        "variant_type": exp.variant_type,
        "traffic_allocation": exp.traffic_allocation,
        "holdout_percentage": exp.holdout_percentage,
        "ramp_config": exp.ramp_config,
        "guardrail_config": exp.guardrail_config,
        "sequential_config": exp.sequential_config,
        "power_config": exp.power_config,
        "summary": exp.summary,
        "winner_variant_id": exp.winner_variant_id,
        "concluded_at": exp.concluded_at.isoformat() if exp.concluded_at else None,
        "cross_template_enabled": exp.cross_template_enabled,
        "source_template": exp.source_template,
        "target_templates": exp.target_templates,
        "bridge_strategy": exp.bridge_strategy,
        "propagation_mode": exp.propagation_mode,
        "pause_reason": exp.pause_reason,
        "bandit_enabled": getattr(exp, "bandit_enabled", False),
        "bandit_type": getattr(exp, "bandit_type", None),
        "bandit_config": getattr(exp, "bandit_config", None),
        "bandit_reward_type": getattr(exp, "bandit_reward_type", None),
        "burn_in_pulls": getattr(exp, "burn_in_pulls", None),
        "exploitation_threshold": getattr(exp, "exploitation_threshold", None),
    }


@routes.post("/abtest/experiments")
async def create_handler(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)
    if not isinstance(body, dict):
        return web.json_response({"error": "invalid json body"}, status=400)

    name = (body.get("name") or "").strip()
    variant_type = (body.get("variant_type") or "").strip()
    variants = body.get("variants")
    if not name or not variant_type:
        return web.json_response({"error": "name and variant_type are required"}, status=400)
    if not isinstance(variants, list) or not variants:
        return web.json_response({"error": "variants must be a non-empty list"}, status=400)

    try:
        exp = await create_experiment(
            request.app["db_cfg"],
            {
                "name": name,
                "description": body.get("description") or "",
                "variant_type": variant_type,
                "variants": variants,
                "config": body.get("config") or {},
                # Cross-template fields
                "cross_template_enabled": body.get("cross_template_enabled", False),
                "source_template": body.get("source_template"),
                "target_templates": body.get("target_templates"),
                "bridge_strategy": body.get("bridge_strategy"),
                "propagation_mode": body.get("propagation_mode"),
            },
        )
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)

    return web.json_response(_experiment_dict(exp), status=201)


@routes.get("/abtest/experiments")
async def list_handler(request: web.Request) -> web.Response:
    status = request.query.get("status") or None
    experiments = await list_experiments(request.app["db_cfg"], status)
    return web.json_response({"experiments": [_experiment_dict(e) for e in experiments]})


async def _transition(request: web.Request, fn) -> web.Response:
    exp_id = _parse_exp_id(request)
    if exp_id is None:
        return web.json_response({"error": "invalid experiment id"}, status=400)
    try:
        await fn(request.app["db_cfg"], exp_id)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=404)
    return web.json_response({"ok": True, "id": exp_id})


@routes.post("/abtest/experiments/{id}/start")
async def start_handler(request: web.Request) -> web.Response:
    return await _transition(request, start_experiment)


@routes.post("/abtest/experiments/{id}/pause")
async def pause_handler(request: web.Request) -> web.Response:
    return await _transition(request, pause_experiment)


@routes.post("/abtest/experiments/{id}/conclude")
async def conclude_handler(request: web.Request) -> web.Response:
    exp_id = _parse_exp_id(request)
    if exp_id is None:
        return web.json_response({"error": "invalid experiment id"}, status=400)
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)
    winner_id = body.get("winner_variant_id")
    if not isinstance(winner_id, int):
        return web.json_response({"error": "winner_variant_id (int) is required"}, status=400)
    try:
        await conclude_experiment(request.app["db_cfg"], exp_id, winner_id)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=404)
    return web.json_response({"ok": True, "id": exp_id})


@routes.get("/abtest/experiments/{id}/results")
async def results_handler(request: web.Request) -> web.Response:
    exp_id = _parse_exp_id(request)
    if exp_id is None:
        return web.json_response({"error": "invalid experiment id"}, status=400)
    exp = await get_experiment(request.app["db_cfg"], exp_id)
    if exp is None:
        return web.json_response({"error": f"Experiment {exp_id} not found"}, status=404)
    try:
        window_days = int(request.query.get("window_days", 7))
    except ValueError:
        return web.json_response({"error": "invalid window_days"}, status=400)

    results = await aggregate_results(
        exp_id, window_days=window_days, db_cfg=request.app.get("db_cfg")
    )
    return web.json_response(
        {
            "experiment_id": exp_id,
            "window_days": window_days,
            "variants": [
                {
                    "variant_id": v.variant_id,
                    "variant_name": v.variant_name,
                    "is_control": v.is_control,
                    "sample_size": v.sample_size,
                    "question_reduction_rate": v.question_reduction_rate,
                    "p_value": v.p_value,
                    "outcome_status": v.outcome_status,
                    "cost_per_interaction": v.cost_per_interaction,
                    "tokens_per_interaction": v.tokens_per_interaction,
                    "success_rate": v.success_rate,
                }
                for v in results.variants
            ],
        }
    )
