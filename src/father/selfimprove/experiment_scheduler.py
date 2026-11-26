"""Daily cron orchestration for A/B experiments.

Runs the measurement/guardrail/stopping pipeline for every running experiment.
Per-experiment order (Task 5 review decision):

1. :func:`aggregate_results` + :func:`persist_results` — produce fresh
   ``ExperimentResult`` rows that the outcome guardrail reads.
2. :func:`check_guardrails` — configured absolute cost / outcome thresholds.
3. Control-relative cost guardrail — a treatment whose total cost exceeds
   ``multiplier * control cost`` pauses the experiment.
4. Sequential test update + early-stop conclusion.

The control-relative cost semantic is implemented here (scheduler layer) rather
than in ``guardrails.py`` (approved, unchanged) per the decided design.

Also includes power monitoring cron (SI-5 v2-2 Phase 2 Task 6).
"""

from __future__ import annotations

import logging
import os
from typing import Any

from aiohttp import web
from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.analysis import aggregate_results, persist_results
from src.father.selfimprove.experiment import conclude_experiment
from src.father.selfimprove.guardrails import GuardrailResult, check_guardrails
from src.father.selfimprove.power_agent import Alert, run_power_monitor_once
from src.father.selfimprove.sequential_test import should_stop_early, update_sequential_test
from src.models import AiCostLog, Experiment, ExperimentVariant

logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_COST_MULTIPLIER",
    "abtest_cron",
    "run_experiment_cron",
    "power_monitor_cron",
    "run_auto_rollback_cron",
    "_check_control_relative_cost",
]

DEFAULT_COST_MULTIPLIER = 2.0
DEFAULT_SEQUENTIAL_ALPHA = 0.05
DEFAULT_MAX_LOOKS = 3


def _get_cost_multiplier() -> float:
    """Return the control-relative cost multiplier from env, defaulting to 2.0."""
    raw = os.getenv("ABTEST_GUARDRAIL_COST_MULTIPLIER")
    if raw is None:
        return DEFAULT_COST_MULTIPLIER
    try:
        return float(raw)
    except ValueError:
        logger.warning(
            "Invalid ABTEST_GUARDRAIL_COST_MULTIPLIER=%r; using %s",
            raw,
            DEFAULT_COST_MULTIPLIER,
        )
        return DEFAULT_COST_MULTIPLIER


async def _variant_total_cost(sm, exp_id: int, variant_id: int) -> float:
    """Total AiCostLog cost attributed to one experiment variant."""
    async with sm() as session:
        total = await session.scalar(
            select(func.coalesce(func.sum(AiCostLog.cost), 0.0)).where(
                AiCostLog.experiment_id == exp_id,
                AiCostLog.experiment_variant_id == variant_id,
            )
        )
        return float(total or 0.0)


async def _check_control_relative_cost(
    exp, variants, sm, multiplier: float
) -> GuardrailResult | None:
    """Evaluate `treatment cost > multiplier * control cost` → pause.

    Returns ``None`` when there is no control variant or the control cost is
    zero (nothing to compare against — not an error). Otherwise returns a
    :class:`GuardrailResult` describing which treatment breached the ratio.
    """
    control = next((v for v in variants if v.is_control), None)
    if control is None:
        return None
    control_cost = await _variant_total_cost(sm, exp.id, control.id)
    if control_cost <= 0:
        return None
    threshold = multiplier * control_cost
    for variant in variants:
        if variant.is_control:
            continue
        variant_cost = await _variant_total_cost(sm, exp.id, variant.id)
        if variant_cost > threshold:
            return GuardrailResult(
                paused=True,
                reason=(f"cost {variant_cost:.2f} > {multiplier}x control cost {control_cost:.2f}"),
                variant_id=variant.id,
            )
    return None


async def _pause_experiment(exp_id: int, db_cfg: DatabaseConfig) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is not None:
            exp.status = "paused"
            await session.commit()


def _sequential_params(exp: Experiment) -> dict[str, Any]:
    """Resolve sequential-test parameters from exp config, falling back to env."""
    cfg = exp.sequential_config or {}
    try:
        alpha = float(
            cfg.get("alpha", os.getenv("ABTEST_SEQUENTIAL_ALPHA", DEFAULT_SEQUENTIAL_ALPHA))
        )
    except (TypeError, ValueError):
        alpha = DEFAULT_SEQUENTIAL_ALPHA
    try:
        max_looks = int(cfg.get("max_looks", DEFAULT_MAX_LOOKS))
    except (TypeError, ValueError):
        max_looks = DEFAULT_MAX_LOOKS
    return {
        "method": cfg.get("method") or os.getenv("ABTEST_SEQUENTIAL_METHOD", "pocock"),
        "alpha": alpha,
        "max_looks": max_looks,
    }


async def run_experiment_cron(db_cfg: DatabaseConfig | None = None, window_days: int = 7) -> dict:
    """Run the daily A/B experiment maintenance pass.

    Processes every experiment currently in ``running`` status. Returns a
    summary dict with counts and per-experiment pause/conclude/error entries.
    """
    if db_cfg is None:
        db_cfg = DatabaseConfig()
    sm = get_sessionmaker(db_cfg)

    async with sm() as session:
        running = (
            (await session.execute(select(Experiment).where(Experiment.status == "running")))
            .scalars()
            .all()
        )

    multiplier = _get_cost_multiplier()
    summary: dict[str, Any] = {
        "experiments_checked": 0,
        "paused": [],
        "concluded": [],
        "errors": [],
    }

    for exp in running:
        summary["experiments_checked"] += 1
        try:
            results = await aggregate_results(exp.id, window_days=window_days, db_cfg=db_cfg)
            await persist_results(exp.id, results, db_cfg=db_cfg)

            guardrail = await check_guardrails(exp.id)
            if guardrail.paused:
                summary["paused"].append(
                    {
                        "experiment_id": exp.id,
                        "variant_id": guardrail.variant_id,
                        "reason": guardrail.reason,
                    }
                )
                continue

            async with sm() as session:
                variants = (
                    (
                        await session.execute(
                            select(ExperimentVariant).where(
                                ExperimentVariant.experiment_id == exp.id
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
            relative = await _check_control_relative_cost(exp, variants, sm, multiplier)
            if relative is not None and relative.paused:
                await _pause_experiment(exp.id, db_cfg)
                summary["paused"].append(
                    {
                        "experiment_id": exp.id,
                        "variant_id": relative.variant_id,
                        "reason": relative.reason,
                    }
                )
                continue

            variant_results = {
                vm.variant_id: {"p_value": vm.p_value}
                for vm in results.variants
                if vm.p_value is not None
            }
            if variant_results:
                params = _sequential_params(exp)
                sequential = update_sequential_test(
                    exp.id,
                    variant_results,
                    method=params["method"],
                    alpha=params["alpha"],
                    max_looks=params["max_looks"],
                )
                if sequential.stop and should_stop_early(exp.id):
                    winner = sequential.stopped_variant_id
                    if winner is not None:
                        await conclude_experiment(db_cfg, exp.id, winner, actor="scheduler")
                        summary["concluded"].append(
                            {"experiment_id": exp.id, "winner_variant_id": winner}
                        )
        except Exception as exc:
            logger.exception("AB test cron: experiment %s failed", exp.id)
            summary["errors"].append({"experiment_id": exp.id, "error": str(exc)})

    return summary


async def _notify_power_alerts(alerts: list[Alert], db_cfg: DatabaseConfig) -> None:
    """Send power alerts via existing notification infrastructure."""
    from src.config import load_config
    from src.services.telegram_sender import send_telegram

    try:
        cfg = load_config("config")
        token = cfg.telegram.bot_token
        owner_id = cfg.telegram.owner_id
    except Exception as e:
        logger.warning(f"Could not load telegram config for alerts: {e}")
        return

    for alert in alerts:
        severity_emoji = {"info": "ℹ️", "warning": "⚠️", "critical": "🚨"}.get(alert.severity, "📢")
        message = f"{severity_emoji} Power Alert: {alert.type.replace('_', ' ').title()}\n{alert.message}"
        try:
            await send_telegram(token, owner_id, message)
        except Exception as e:
            logger.warning(f"Failed to send power alert notification: {e}")


async def power_monitor_cron(app: web.Application) -> web.Response:
    """Run power monitor every 6h (configurable via POWER_MONITOR_INTERVAL_HOURS).

    Checks all running experiments with power_config for:
    - Underpowered experiments (power < 0.5 at >50% planned N)
    - High power experiments ready for early conclusion (power > 0.95)

    Sends alerts via Telegram to owner.
    """
    if not app.get("experiment_abtest_enabled", False):
        return web.json_response({"status": "disabled"}, status=200)
    db_cfg = app.get("db_cfg")
    try:
        alerts = await run_power_monitor_once(db_cfg)
        if alerts:
            await _notify_power_alerts(alerts, db_cfg)
        return web.json_response({"status": "ok", "alerts_count": len(alerts)})
    except Exception:
        logger.exception("Power monitor cron failed")
        return web.json_response({"status": "error"}, status=500)


async def abtest_cron(request: web.Request) -> web.Response:
    """aiohttp wrapper around :func:`run_experiment_cron`.

    Used both by the daily scheduler job and the ``POST /cron/abtest`` route.
    """
    app = request.app
    if not app.get("experiment_abtest_enabled", False):
        return web.json_response({"status": "disabled"}, status=200)
    db_cfg = app.get("db_cfg")
    try:
        summary = await run_experiment_cron(db_cfg=db_cfg)
        return web.json_response({"status": "ok", **summary})
    except Exception:
        logger.exception("AB test cron failed")
        return web.json_response({"status": "error"}, status=500)


async def run_auto_rollback_cron(app: web.Application) -> web.Response:
    """Run auto-rollback check every hour (configurable via AUTO_ROLLBACK_INTERVAL_HOURS).

    Calls :func:`auto_rollback_check` to find and rollback variants with
    reward < baseline - N*sigma.

    Returns:
        web.Response with status and rollback details
    """
    if not app.get("experiment_abtest_enabled", False):
        return web.json_response({"status": "disabled"}, status=200)
    db_cfg = app.get("db_cfg")
    try:
        from src.father.selfimprove.optimizer_ops import auto_rollback_check

        result = await auto_rollback_check(db_cfg)
        return web.json_response({"status": "ok", **result})
    except Exception:
        logger.exception("Auto-rollback cron failed")
        return web.json_response({"status": "error"}, status=500)
