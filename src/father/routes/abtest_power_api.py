"""REST API for experiment power analysis and sample-size endpoints."""

from __future__ import annotations

from aiohttp import web

from src.father.routes import routes
from src.father.routes.abtest_common import _parse_exp_id
from src.father.selfimprove.experiment import get_experiment
from src.father.selfimprove.power_analysis import (
    sample_size_continuous,
    sample_size_two_proportion,
    sequential_sample_size,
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
