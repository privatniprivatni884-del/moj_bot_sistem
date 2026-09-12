"""REST API for A/B experiment lifecycle management."""

from __future__ import annotations

from typing import Any

from aiohttp import web

from src.father.routes import routes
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
from src.father.selfimprove.power_analysis import (
    sample_size_continuous,
    sample_size_two_proportion,
    sequential_sample_size,
)

__all__ = ["abtest_cron"]


def _parse_exp_id(request: web.Request) -> int | None:
    raw = request.match_info.get("id")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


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


@routes.post("/api/experiments/sample-size")
async def sample_size_handler(request: web.Request) -> web.Response:
    """Calculate required sample size for a new experiment design.

    Body parameters:
    - outcome_type: "proportion" | "continuous"
    - baseline_rate: baseline proportion/mean (for proportion)
    - mde: minimum detectable effect (absolute difference)
    - std_dev: standard deviation (for continuous, default 1.0)
    - alpha: significance level (default 0.05)
    - power: target power (default 0.80)
    - two_sided: two-sided test (default true)
    - sequential_method: "pocock" | "obrien_fleming" | null (default null)
    - max_looks: max interim looks (default 3)
    """
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    if not isinstance(body, dict):
        return web.json_response({"error": "invalid json body"}, status=400)

    outcome_type = (body.get("outcome_type") or "proportion").strip()
    alpha = float(body.get("alpha", 0.05))
    power = float(body.get("power", 0.80))
    two_sided = bool(body.get("two_sided", True))
    sequential_method = body.get("sequential_method")
    max_looks = int(body.get("max_looks", 3))

    if not 0.0 < alpha < 1.0:
        return web.json_response({"error": "alpha must be in (0, 1)"}, status=400)
    if not 0.0 < power < 1.0:
        return web.json_response({"error": "power must be in (0, 1)"}, status=400)
    if max_looks < 1:
        return web.json_response({"error": "max_looks must be >= 1"}, status=400)
    if sequential_method and sequential_method not in ("pocock", "obrien_fleming"):
        return web.json_response(
            {"error": "sequential_method must be 'pocock' or 'obrien_fleming'"}, status=400
        )

    try:
        if outcome_type == "proportion":
            baseline_rate = float(body.get("baseline_rate", 0))
            mde = float(body.get("mde", 0))
            if not 0.0 <= baseline_rate <= 1.0:
                return web.json_response({"error": "baseline_rate must be in [0, 1]"}, status=400)
            if mde <= 0.0:
                return web.json_response({"error": "mde must be > 0"}, status=400)
            if baseline_rate + mde > 1.0:
                return web.json_response({"error": "baseline_rate + mde must be <= 1"}, status=400)

            fixed_n = sample_size_two_proportion(baseline_rate, mde, alpha, power, two_sided)

        elif outcome_type == "continuous":
            baseline_mean = float(body.get("baseline_mean", 0))
            mde = float(body.get("mde", 0))
            std_dev = float(body.get("std_dev", 1.0))
            if mde <= 0.0:
                return web.json_response({"error": "mde must be > 0"}, status=400)
            if std_dev <= 0.0:
                return web.json_response({"error": "std_dev must be > 0"}, status=400)

            fixed_n = sample_size_continuous(baseline_mean, mde, std_dev, alpha, power, two_sided)

        else:
            return web.json_response(
                {"error": "outcome_type must be 'proportion' or 'continuous'"}, status=400
            )

    except (TypeError, ValueError) as exc:
        return web.json_response({"error": f"invalid parameter: {exc}"}, status=400)

    if sequential_method and max_looks > 1:
        seq_n = sequential_sample_size(fixed_n, sequential_method, max_looks, alpha)
        inflation_factor = seq_n / fixed_n
    else:
        seq_n = fixed_n
        inflation_factor = 1.0

    return web.json_response(
        {
            "outcome_type": outcome_type,
            "fixed_sample_size_per_group": fixed_n,
            "sequential_sample_size_per_group": seq_n,
            "inflation_factor": round(inflation_factor, 4),
            "parameters": {
                "alpha": alpha,
                "power": power,
                "two_sided": two_sided,
                "sequential_method": sequential_method,
                "max_looks": max_looks,
            },
        },
        status=200,
    )


@routes.get("/api/experiments/{id}/power-analysis")
async def power_analysis_handler(request: web.Request) -> web.Response:
    """Get power analysis for an existing experiment (post-hoc)."""
    exp_id = _parse_exp_id(request)
    if exp_id is None:
        return web.json_response({"error": "invalid experiment id"}, status=400)

    exp = await get_experiment(request.app["db_cfg"], exp_id)
    if exp is None:
        return web.json_response({"error": f"Experiment {exp_id} not found"}, status=404)

    # Get latest aggregated results for post-hoc power
    try:
        window_days = int(request.query.get("window_days", 7))
    except ValueError:
        return web.json_response({"error": "invalid window_days"}, status=400)

    from src.father.selfimprove.analysis import aggregate_results
    from src.father.selfimprove.power_analysis import achieved_power_two_proportion

    results = await aggregate_results(exp_id, window_days=window_days, db_cfg=request.app.get("db_cfg"))

    # Find control and treatment variant metrics
    control = None
    treatment = None
    for v in results.variants:
        if v.is_control:
            control = v
        elif treatment is None:
            treatment = v

    if control is None or treatment is None:
        return web.json_response(
            {"error": "experiment must have at least one control and one treatment variant"},
            status=400,
        )

    # Calculate post-hoc power for proportion outcome
    if (
        control.question_reduction_rate is not None
        and treatment.question_reduction_rate is not None
        and control.sample_size > 0
        and treatment.sample_size > 0
    ):
        # Use average sample size per group
        n_control = control.sample_size
        n_treatment = treatment.sample_size
        baseline_rate = control.question_reduction_rate
        mde = treatment.question_reduction_rate - control.question_reduction_rate
        achieved_power = achieved_power_two_proportion(
            n_control, n_treatment, baseline_rate, mde, alpha=0.05, two_sided=True
        )
    else:
        achieved_power = None

    return web.json_response(
        {
            "experiment_id": exp_id,
            "window_days": window_days,
            "achieved_power": achieved_power,
            "control": {
                "variant_id": control.variant_id,
                "variant_name": control.variant_name,
                "sample_size": control.sample_size,
                "rate": control.question_reduction_rate,
            },
            "treatment": {
                "variant_id": treatment.variant_id,
                "variant_name": treatment.variant_name,
                "sample_size": treatment.sample_size,
                "rate": treatment.question_reduction_rate,
            },
        }
    )


@routes.get("/api/experiments/{id}/sample-size")
async def experiment_sample_size_handler(request: web.Request) -> web.Response:
    """Get recommended sample size for an experiment based on its power_config.

    Reads experiment.power_config JSONB field and computes sequential sample size.
    """
    exp_id = _parse_exp_id(request)
    if exp_id is None:
        return web.json_response({"error": "invalid experiment id"}, status=400)

    exp = await get_experiment(request.app["db_cfg"], exp_id)
    if exp is None:
        return web.json_response({"error": f"Experiment {exp_id} not found"}, status=404)

    power_config = exp.power_config or {}

    if not power_config:
        return web.json_response(
            {"error": "experiment has no power_config; use POST /api/experiments/sample-size instead"},
            status=400,
        )

    outcome_type = power_config.get("outcome_type", "proportion")
    alpha = float(power_config.get("alpha", 0.05))
    power = float(power_config.get("power", 0.80))
    two_sided = bool(power_config.get("two_sided", True))
    sequential_method = power_config.get("sequential_method")
    max_looks = int(power_config.get("max_looks", 3))

    try:
        if outcome_type == "proportion":
            baseline_rate = float(power_config.get("baseline_rate", 0))
            mde = float(power_config.get("mde", 0))
            fixed_n = sample_size_two_proportion(baseline_rate, mde, alpha, power, two_sided)
        elif outcome_type == "continuous":
            baseline_mean = float(power_config.get("baseline_mean", 0))
            mde = float(power_config.get("mde", 0))
            std_dev = float(power_config.get("std_dev", 1.0))
            fixed_n = sample_size_continuous(baseline_mean, mde, std_dev, alpha, power, two_sided)
        else:
            return web.json_response(
                {"error": "power_config.outcome_type must be 'proportion' or 'continuous'"}, status=400
            )
    except (TypeError, ValueError) as exc:
        return web.json_response({"error": f"invalid power_config: {exc}"}, status=400)

    if sequential_method and max_looks > 1:
        seq_n = sequential_sample_size(fixed_n, sequential_method, max_looks, alpha)
        inflation_factor = seq_n / fixed_n
    else:
        seq_n = fixed_n
        inflation_factor = 1.0

    return web.json_response(
        {
            "experiment_id": exp_id,
            "outcome_type": outcome_type,
            "fixed_sample_size_per_group": fixed_n,
            "sequential_sample_size_per_group": seq_n,
            "inflation_factor": round(inflation_factor, 4),
            "power_config": power_config,
        }
    )
