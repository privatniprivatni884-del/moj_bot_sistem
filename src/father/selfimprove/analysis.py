"""Automated results computation for A/B experiments.

Combines SI-1 outcome measurement (`measure_outcome`) with per-variant cost
data (`AiCostLog`) and persists the aggregated results into `ExperimentResult`
rows for later consumption by guardrails / reporting.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import Integer, func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.outcome_tracker import (
    IMPROVEMENT_THRESHOLD,
    MIN_SAMPLE_SIZE,
    SIGNIFICANCE_THRESHOLD,
    measure_outcome,
)
from src.models import (
    AiCostLog,
    AiDecision,
    ExperimentAssignment,
    ExperimentResult,
    ExperimentVariant,
)

__all__ = [
    "VariantMetrics",
    "ExperimentResults",
    "aggregate_results",
    "compute_variant_metrics",
    "persist_results",
    "classify_variant_outcome",
    "compute_cohort_metrics",
    "aggregate_results_by_cohort",
]


@dataclass
class VariantMetrics:
    """Per-variant computed metrics for a single measurement window."""

    experiment_id: int
    variant_id: int
    variant_name: str
    is_control: bool
    window_days: int
    sample_size: int = 0
    question_reduction_rate: float | None = None
    p_value: float | None = None
    outcome_status: str | None = None
    cost_per_interaction: float | None = None
    tokens_per_interaction: float | None = None
    success_rate: float | None = None


@dataclass
class ExperimentResults:
    """Aggregated metrics across all variants of one experiment."""

    experiment_id: int
    window_days: int
    variants: list[VariantMetrics] = field(default_factory=list)


def classify_variant_outcome(
    sample_size: int, reduction: float | None, p_value: float | None
) -> str | None:
    """Classify a variant outcome using the SI-1 vocabulary.

    Returns "improved" / "worsened" / "no_change" / "insufficient_data".
    """
    if sample_size < MIN_SAMPLE_SIZE or reduction is None or p_value is None:
        return "insufficient_data"
    if p_value < SIGNIFICANCE_THRESHOLD and reduction > IMPROVEMENT_THRESHOLD:
        return "improved"
    if p_value < SIGNIFICANCE_THRESHOLD and reduction < -IMPROVEMENT_THRESHOLD:
        return "worsened"
    return "no_change"


async def compute_variant_metrics(
    exp_id: int, variant_id: int, window_days: int, db_cfg: DatabaseConfig | None = None
) -> VariantMetrics:
    """Compute metrics for a single variant across one measurement window."""
    if db_cfg is None:
        sm = get_sessionmaker(None)
    else:
        sm = get_sessionmaker(db_cfg)

    async with sm() as session:
        variant = await session.get(ExperimentVariant, variant_id)
        if variant is None or variant.experiment_id != exp_id:
            raise ValueError(f"Variant {variant_id} not found for experiment {exp_id}")

        decisions = (
            (
                await session.execute(
                    select(AiDecision.id).where(
                        AiDecision.experiment_id == exp_id,
                        AiDecision.experiment_variant_id == variant_id,
                    )
                )
            )
            .scalars()
            .all()
        )

        cost_row = (
            await session.execute(
                select(
                    func.coalesce(func.sum(AiCostLog.cost), 0.0),
                    func.coalesce(func.sum(AiCostLog.input_tokens), 0),
                    func.coalesce(func.sum(AiCostLog.output_tokens), 0),
                    func.coalesce(func.sum(func.cast(AiCostLog.success, Integer)), 0),
                    func.count(AiCostLog.id),
                ).where(
                    AiCostLog.experiment_id == exp_id,
                    AiCostLog.experiment_variant_id == variant_id,
                )
            )
        ).one()
        total_cost, in_tokens, out_tokens, success_count, cost_count = cost_row

    vname = variant.name
    is_control = variant.is_control

    reductions: list[float] = []
    p_values: list[float] = []
    for decision_id in decisions:
        measurement = await measure_outcome(decision_id, window_days, db_cfg=db_cfg)
        if measurement is None:
            continue
        reductions.append(measurement.metric_value)
        if measurement.p_value is not None:
            p_values.append(measurement.p_value)

    sample_size = len(reductions)
    reduction = sum(reductions) / len(reductions) if reductions else None
    p_value = min(p_values) if p_values else None
    outcome_status = classify_variant_outcome(sample_size, reduction, p_value)

    denom = cost_count if cost_count else None
    cost_per_interaction = round(total_cost / denom, 6) if denom else None
    tokens_per_interaction = round((in_tokens + out_tokens) / denom, 6) if denom else None
    success_rate = round(success_count / cost_count, 6) if cost_count else None

    return VariantMetrics(
        experiment_id=exp_id,
        variant_id=variant_id,
        variant_name=vname,
        is_control=is_control,
        window_days=window_days,
        sample_size=sample_size,
        question_reduction_rate=round(reduction, 6) if reduction is not None else None,
        p_value=round(p_value, 6) if p_value is not None else None,
        outcome_status=outcome_status,
        cost_per_interaction=cost_per_interaction,
        tokens_per_interaction=tokens_per_interaction,
        success_rate=success_rate,
    )


async def aggregate_results(
    exp_id: int, window_days: int = 7, db_cfg: DatabaseConfig | None = None
) -> ExperimentResults:
    """Compute metrics for every variant of an experiment at a window."""
    if db_cfg is None:
        db_cfg = DatabaseConfig()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        variants = (
            (
                await session.execute(
                    select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
                )
            )
            .scalars()
            .all()
        )
    variant_metrics = [
        await compute_variant_metrics(exp_id, v.id, window_days, db_cfg=db_cfg) for v in variants
    ]
    return ExperimentResults(
        experiment_id=exp_id, window_days=window_days, variants=variant_metrics
    )


async def persist_results(
    exp_id: int, results: ExperimentResults, db_cfg: DatabaseConfig | None = None
) -> None:
    """Upsert computed results into ExperimentResult on (exp, variant, window)."""
    if db_cfg is None:
        db_cfg = DatabaseConfig()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        for vm in results.variants:
            existing = await session.scalar(
                select(ExperimentResult).where(
                    ExperimentResult.experiment_id == exp_id,
                    ExperimentResult.variant_id == vm.variant_id,
                    ExperimentResult.window_days == vm.window_days,
                )
            )
            if existing is None:
                existing = ExperimentResult(
                    experiment_id=exp_id,
                    variant_id=vm.variant_id,
                    window_days=vm.window_days,
                )
                session.add(existing)
            existing.sample_size = vm.sample_size
            existing.question_reduction_rate = vm.question_reduction_rate
            existing.p_value = vm.p_value
            existing.outcome_status = vm.outcome_status
            existing.cost_per_interaction = vm.cost_per_interaction
            existing.tokens_per_interaction = vm.tokens_per_interaction
            existing.success_rate = vm.success_rate
        await session.commit()


async def compute_cohort_metrics(
    exp_id: int, cohort_name: str, window_days: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Compute metrics for a specific cohort within experiment."""
    if db_cfg is None:
        db_cfg = DatabaseConfig()
    sm = get_sessionmaker(db_cfg)

    async with sm() as session:
        # Get all assignments for this cohort in this experiment
        assignments = await session.execute(
            select(ExperimentAssignment).where(
                ExperimentAssignment.experiment_id == exp_id,
                ExperimentAssignment.assignment_type == "cohort",
                ExperimentAssignment.assignment_key == cohort_name,
            )
        )
        assigned_variant_ids = [row[0].variant_id for row in assignments.all()]

        if not assigned_variant_ids:
            return {}

        # Compute metrics for these variants
        from src.father.selfimprove.analysis import compute_variant_metrics
        variant_metrics = []
        for vid in assigned_variant_ids:
            vm = await compute_variant_metrics(exp_id, vid, window_days, db_cfg=db_cfg)
            variant_metrics.append(vm)

        # Aggregate
        return {
            "cohort_name": cohort_name,
            "variants": variant_metrics,
            "window_days": window_days,
        }


async def aggregate_results_by_cohort(
    exp_id: int, window_days: int = 7, db_cfg: DatabaseConfig | None = None
) -> dict[str, dict]:
    """Returns {cohort_name: cohort_results} for all cohorts in experiment."""
    if db_cfg is None:
        db_cfg = DatabaseConfig()
    sm = get_sessionmaker(db_cfg)

    async with sm() as session:
        # Get all distinct cohorts for this experiment
        result = await session.execute(
            select(ExperimentAssignment.assignment_key).where(
                ExperimentAssignment.experiment_id == exp_id,
                ExperimentAssignment.assignment_type == "cohort",
            ).distinct()
        )
        cohort_names = [row[0] for row in result.all()]

    results = {}
    for cohort in cohort_names:
        results[cohort] = await compute_cohort_metrics(exp_id, cohort, window_days, db_cfg)

    return results
