"""Guardrail checks for A/B experiments: cost, outcome, auto-pause."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models import AiCostLog, Experiment, ExperimentResult, ExperimentVariant

__all__ = [
    "GuardrailResult",
    "check_guardrails",
    "evaluate_cost_guardrail",
    "evaluate_outcome_guardrail",
]


@dataclass
class GuardrailResult:
    """Result of a guardrail evaluation."""

    paused: bool
    reason: str = ""
    variant_id: int | None = None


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


async def _pause_experiment(exp_id: int) -> None:
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is not None:
            exp.status = "paused"
            await session.commit()
