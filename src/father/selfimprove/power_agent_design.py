"""Power-aware experiment design suggestion."""

from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.father.selfimprove.power_analysis import (
    sample_size_continuous,
    sample_size_two_proportion,
)

logger = logging.getLogger(__name__)


async def suggest_experiment_design(
    db_cfg: DatabaseConfig | None = None,
    *,
    template: str,
    intent: str = "general",
    outcome_type: str = "proportion",
    target_power: float = 0.8,
    target_alpha: float = 0.05,
    default_baseline_rate: float = 0.15,
    default_mde: float = 0.03,
    traffic_per_day: int | None = None,
) -> dict:
    """Suggest experiment design configuration based on historical data.

    Queries historical metrics for the template/intent to estimate:
    - baseline_rate (control conversion rate)
    - traffic/day (for duration estimation)
    - variance (for continuous outcomes)

    Returns a feasible power_config dict with duration estimate.

    Args:
        db_cfg: Database configuration
        template: Bot template (e.g., "frizer", "kozmeticki_salon")
        intent: Experiment intent (e.g., "booking", "cost_optimization")
        outcome_type: "proportion" or "continuous"
        target_power: Target statistical power
        target_alpha: Target significance level
        default_baseline_rate: Fallback baseline rate
        default_mde: Fallback MDE
        traffic_per_day: Optional override for daily traffic estimate

    Returns:
        Dict with power_config fields plus duration_days and feasibility_note.
    """
    from sqlalchemy import select

    from src.database import get_sessionmaker
    from src.father.selfimprove.analysis import aggregate_results
    from src.models.father import Experiment

    if db_cfg is None:
        db_cfg = DatabaseConfig()

    # Query historical experiments for this template
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        historical = (
            (await session.execute(
                select(Experiment).where(
                    Experiment.template == template,
                    Experiment.status.in_(["concluded", "running"]),
                )
            ))
            .scalars()
            .all()
        )

    baseline_rate = default_baseline_rate
    mde = default_mde
    estimated_traffic_per_day = traffic_per_day or 50  # default
    std_dev = 1.0

    if historical:
        # Aggregate historical data from most recent concluded experiment
        for exp in reversed(historical):
            try:
                results = await aggregate_results(exp.id, window_days=30, db_cfg=db_cfg)
                control = next((v for v in results.variants if v.is_control), None)
                if control and control.question_reduction_rate is not None and control.sample_size > 100:
                    baseline_rate = control.question_reduction_rate
                    # Estimate traffic from sample size over window
                    estimated_traffic_per_day = max(10, control.sample_size // 30)
                    break
            except Exception:
                continue

    # If intent suggests cost optimization, use continuous outcome
    if "cost" in intent.lower() or "revenue" in intent.lower():
        outcome_type = "continuous"
        # Estimate std_dev from historical cost data
        for exp in reversed(historical):
            try:
                results = await aggregate_results(exp.id, window_days=30, db_cfg=db_cfg)
                control = next((v for v in results.variants if v.is_control), None)
                if control and control.cost_per_interaction is not None:
                    std_dev = max(0.01, control.cost_per_interaction * 0.5)  # heuristic
                    baseline_rate = control.cost_per_interaction
                    break
            except Exception:
                continue

    # Calculate required sample size

    if outcome_type == "proportion":
        per_variant = sample_size_two_proportion(
            baseline_rate=baseline_rate,
            mde=mde,
            alpha=target_alpha,
            power=target_power,
            two_sided=True,
        )
    else:
        per_variant = sample_size_continuous(
            baseline_mean=baseline_rate,
            mde=mde,
            std_dev=std_dev,
            alpha=target_alpha,
            power=target_power,
            two_sided=True,
        )

    total_n = per_variant * 2
    duration_days = max(7, total_n // max(1, estimated_traffic_per_day))

    config = {
        "outcome_type": outcome_type,
        "baseline_rate": baseline_rate,
        "mde": mde,
        "alpha": target_alpha,
        "power": target_power,
        "two_sided": True,
        "estimated_traffic_per_day": estimated_traffic_per_day,
        "duration_days": duration_days,
        "feasibility_note": (
            f"Achievable in ~{duration_days} days at ~{estimated_traffic_per_day} visits/day "
            f"(total N={total_n}, per variant={per_variant})"
        ),
    }

    if outcome_type == "continuous":
        config["baseline_mean"] = baseline_rate
        config["std_dev"] = std_dev
        config.pop("baseline_rate", None)

    return config
