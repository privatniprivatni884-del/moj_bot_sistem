"""Guardrail checks for A/B experiments: cost, outcome, auto-pause."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.analysis import compute_cohort_metrics
from src.models import AiCostLog, Experiment, ExperimentResult, ExperimentVariant

__all__ = [
    "GuardrailResult",
    "check_guardrails",
    "check_cohort_guardrails",
    "evaluate_cost_guardrail",
    "evaluate_outcome_guardrail",
]


@dataclass
class GuardrailResult:
    """Result of a guardrail evaluation."""

    paused: bool
    reason: str = ""
    variant_id: int | None = None
    cohort_name: str | None = None


async def evaluate_cost_guardrail(exp_id: int, variant_id: int, threshold: float) -> bool:
    """Return True when summed variant cost exceeds the threshold."""
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        total_cost = await session.scalar(
            select(func.coalesce(func.sum(AiCostLog.cost), 0.0)).where(
                AiCostLog.experiment_id == exp_id,
                AiCostLog.experiment_variant_id == variant_id,
            )
        )
    return float(total_cost or 0.0) > threshold


async def evaluate_outcome_guardrail(exp_id: int, variant_id: int, p_threshold: float) -> bool:
    """Return True when the latest variant outcome indicates degradation.

    Triggers on the latest per-variant result marked ``worsened`` or with a
    p-value below the configured threshold (excluding significant improvements).
    """
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        latest = await session.scalar(
            select(ExperimentResult)
            .where(
                ExperimentResult.experiment_id == exp_id,
                ExperimentResult.variant_id == variant_id,
            )
            .order_by(ExperimentResult.window_days.desc())
            .limit(1)
        )
    if latest is None:
        return False
    if latest.outcome_status == "worsened":
        return True
    if latest.outcome_status != "improved" and latest.p_value is not None:
        return latest.p_value < p_threshold
    return False


async def check_guardrails(exp_id: int) -> GuardrailResult:
    """Evaluate configured guardrails for a running experiment; auto-pause on breach."""
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        if exp.status != "running":
            return GuardrailResult(paused=False)
        config = exp.guardrail_config or {}
        if not config.get("enabled", True):
            return GuardrailResult(paused=False)
        max_cost = config.get("max_cost")
        p_threshold = config.get("p_value_threshold", 0.05)
        variants = (
            (
                await session.execute(
                    select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
                )
            )
            .scalars()
            .all()
        )

    for variant in variants:
        if max_cost is not None and await evaluate_cost_guardrail(
            exp_id, variant.id, float(max_cost)
        ):
            await _pause_experiment(exp_id)
            return GuardrailResult(
                paused=True,
                reason=f"cost threshold exceeded ({max_cost})",
                variant_id=variant.id,
            )
        if p_threshold is not None and await evaluate_outcome_guardrail(
            exp_id, variant.id, float(p_threshold)
        ):
            await _pause_experiment(exp_id)
            return GuardrailResult(
                paused=True,
                reason=f"outcome worsened (p < {p_threshold})",
                variant_id=variant.id,
            )
    return GuardrailResult(paused=False)


async def check_cohort_guardrails(exp_id: int, cohort_name: str) -> GuardrailResult:
    """Evaluate cost/outcome guardrails per cohort."""
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        if exp.status != "running":
            return GuardrailResult(paused=False, cohort_name=cohort_name)
        config = exp.guardrail_config or {}
        if not config.get("enabled", True):
            return GuardrailResult(paused=False, cohort_name=cohort_name)

    # Get cohort metrics
    cohort_data = await compute_cohort_metrics(exp_id, cohort_name, window_days=7, db_cfg=cfg)
    if not cohort_data or not cohort_data.get("variants"):
        return GuardrailResult(paused=False, cohort_name=cohort_name)

    variants = cohort_data["variants"]
    control = next((v for v in variants if v.is_control), None)
    if control is None:
        return GuardrailResult(paused=False, cohort_name=cohort_name)

    control_cost = control.cost_per_interaction or 0.0
    max_cost_multiplier = config.get("max_cost_per_cohort")
    p_threshold = config.get("p_value_threshold", 0.1)

    for variant in variants:
        if variant.is_control:
            continue
        # Cost guardrail: variant cost > threshold * control_cost (only if control_cost > 0)
        if max_cost_multiplier is not None and variant.cost_per_interaction is not None and control_cost > 0:
            threshold = float(max_cost_multiplier) * control_cost
            if variant.cost_per_interaction > threshold:
                await _pause_experiment(exp_id)
                return GuardrailResult(
                    paused=True,
                    reason=f"cohort cost threshold exceeded ({max_cost_multiplier}x control)",
                    variant_id=variant.variant_id,
                    cohort_name=cohort_name,
                )
        # Outcome guardrail: worsened AND p < 0.1
        if p_threshold is not None and variant.outcome_status == "worsened" and variant.p_value is not None:
            if variant.p_value < float(p_threshold):
                await _pause_experiment(exp_id)
                return GuardrailResult(
                    paused=True,
                    reason=f"cohort outcome worsened (p < {p_threshold})",
                    variant_id=variant.variant_id,
                    cohort_name=cohort_name,
                )
    return GuardrailResult(paused=False, cohort_name=cohort_name)


async def _pause_experiment(exp_id: int) -> None:
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is not None:
            exp.status = "paused"
            await session.commit()
