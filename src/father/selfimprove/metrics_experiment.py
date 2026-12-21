"""Experiment context and visualization helpers."""

from __future__ import annotations

import logging
from collections import defaultdict

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.analysis import aggregate_results
from src.father.selfimprove.experiment import list_experiments
from src.models.father import FATHER_SCHEMA

logger = logging.getLogger(__name__)


async def get_experiment_context(
    window_days: int = 7,
    bot_id: str | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    experiments = await list_experiments(db_cfg, status=None)
    out = []
    for exp in experiments:
        try:
            results = await aggregate_results(exp.id, window_days=window_days, db_cfg=db_cfg)
            variants = [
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
            ]
        except Exception:
            logger.exception("Aggregate results failed for experiment %s", exp.id)
            variants = []
        out.append(
            {
                "experiment_id": exp.id,
                "name": exp.name,
                "status": exp.status,
                "variant_type": exp.variant_type,
                "window_days": window_days,
                "variants": variants,
            }
        )
    return out


async def get_bandit_allocation_history(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get allocation probability history for Chart.js stacked area chart."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        from src.models.father import BanditAllocationLog, ExperimentVariant
        rows = (
            await session.execute(
                select(BanditAllocationLog)
                .where(BanditAllocationLog.experiment_id == exp_id)
                .order_by(BanditAllocationLog.created_at)
            )
        ).scalars().all()

        # Get variant names
        variants = (
            await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )
        ).scalars().all()
        variant_names = {v.id: v.name for v in variants}

    by_variant: dict[int, list[dict]] = {}
    for r in rows:
        ctx = r.context or {}
        by_variant.setdefault(r.variant_id, []).append({
            "date": r.created_at.date().isoformat() if r.created_at else None,
            "probability": r.allocation_probability,
            "alpha": ctx.get("alpha"),
            "beta": ctx.get("beta"),
            "method": r.method,
        })

    return {
        "experiment_id": exp_id,
        "variants": [
            {"variant_id": vid, "name": variant_names.get(vid, f"variant_{vid}"), "allocations": allocs}
            for vid, allocs in by_variant.items()
        ],
    }


async def get_sequential_test_history(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get sequential test look history for boundary chart.

    Reconstructs history from ExperimentResult table (each window_days = a look)
    and the experiment's sequential_config. SequentialTest model does not exist;
    state is in-memory only per sequential_test.py.
    """
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        from src.models.father import Experiment, ExperimentResult, ExperimentVariant
        exp = await session.get(Experiment, exp_id)
        if not exp:
            return {"experiment_id": exp_id, "looks": []}

        seq_config = exp.sequential_config or {}
        method = seq_config.get("method", "pocock")
        alpha = seq_config.get("alpha", 0.05)
        max_looks = seq_config.get("max_looks", 3)

        # Get ExperimentResult rows grouped by window_days (each window = a look)
        result_rows = (
            await session.execute(
                select(ExperimentResult)
                .where(ExperimentResult.experiment_id == exp_id)
                .order_by(ExperimentResult.window_days)
            )
        ).scalars().all()

        # Get variant names
        variants = (
            await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )
        ).scalars().all()
        variant_names = {v.id: v.name for v in variants}

    # Group results by window_days (look number)
    by_window: dict[int, list] = defaultdict(list)
    for r in result_rows:
        by_window[r.window_days].append(r)

    # Use sequential_test boundary computation
    from src.father.selfimprove.sequential_test import _compute_boundary, _norm_cdf

    looks = []
    for look_num, (window_days, results) in enumerate(sorted(by_window.items()), start=1):
        if look_num > max_looks:
            break
        boundary_z = _compute_boundary(method=method, alpha=alpha, look=look_num, max_looks=max_looks)
        upper_bound = boundary_z
        lower_bound = -boundary_z

        # For each variant result in this window, compute p-value and check if stopped
        for res in results:
            p_value = res.p_value
            observed_z = 0.0
            stopped = False
            if p_value is not None and p_value > 0:
                from src.father.selfimprove.sequential_test import _norm_ppf
                observed_z = -_norm_ppf(float(p_value) / 2.0)
                stopped = observed_z >= boundary_z

            looks.append({
                "look": look_num,
                "date": res.created_at.date().isoformat() if res.created_at else None,
                "variant_id": res.variant_id,
                "variant_name": variant_names.get(res.variant_id, f"variant_{res.variant_id}"),
                "p_value": p_value,
                "upper_bound": upper_bound,
                "lower_bound": lower_bound,
                "stopped": stopped,
                "method": method,
                "alpha_spent": 2.0 * (1.0 - _norm_cdf(boundary_z)),
                "window_days": window_days,
            })

    return {
        "experiment_id": exp_id,
        "looks": looks,
    }


async def get_guardrail_events(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get guardrail trigger events for timeline.

    NOTE: Guardrail events are not currently persisted (per sequential_test.py and
    guardrails.py design). This function returns empty events with a note.
    Future work: add ExperimentGuardrailEvent model if persistence is needed.
    """
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    # No-op query; guardrail events are not persisted
    return {
        "experiment_id": exp_id,
        "events": [],
        "note": "Guardrail events are not currently persisted. State is evaluated in-memory during guardrail checks.",
    }


async def get_cross_template_results(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get cross-template experiment results with bridge info."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template
    return await aggregate_results_cross_template(exp_id, window_days=7, db_cfg=db_cfg)


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config
    from src.models.father.utils import rebind_father_schema

    default_cfg = load_config("config")
    rebind_father_schema("father1")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema="father1",
    )
