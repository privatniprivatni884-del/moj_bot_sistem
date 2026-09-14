"""Guardrail checks for A/B experiments: cost, outcome, auto-pause."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

import src.database
from src.config import DatabaseConfig
from src.father.selfimprove.analysis import compute_cohort_metrics
from src.models import AiCostLog, Experiment, ExperimentResult, ExperimentVariant
from src.models.father import CrossBotExperimentEntry, CrossTemplateBridge

__all__ = [
    "GuardrailResult",
    "check_guardrails",
    "check_cohort_guardrails",
    "evaluate_cost_guardrail",
    "evaluate_outcome_guardrail",
    "check_bridge_guardrails",
    "calc_bridge_cost",
]


@dataclass
class GuardrailResult:
    """Result of a guardrail evaluation."""

    paused: bool
    reason: str = ""
    variant_id: int | None = None
    cohort_name: str | None = None
    bridge_id: int | None = None


async def evaluate_cost_guardrail(exp_id: int, variant_id: int, threshold: float) -> bool:
    """Return True when summed variant cost exceeds the threshold."""
    cfg = DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)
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
    sm = src.database.get_sessionmaker(cfg)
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
    sm = src.database.get_sessionmaker(cfg)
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
    sm = src.database.get_sessionmaker(cfg)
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
    sm = src.database.get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is not None:
            exp.status = "paused"
            await session.commit()


def _env_bool_guard(name: str, default: bool = False) -> bool:
    import os

    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


async def calc_bridge_cost(bridge_id: int, db_cfg, hours: int = 1) -> float:
    """Sum AiCostLog cost for experiment entries routed through this bridge."""
    from sqlalchemy import func, select

    import src.database
    from src.models.father import AiCostLog, CrossBotExperimentEntry

    sm = src.database.get_sessionmaker(db_cfg)
    async with sm() as session:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

        # Get variant_ids for entries assigned through this bridge
        entry_variant_ids = await session.execute(
            select(CrossBotExperimentEntry.variant_id).where(
                CrossBotExperimentEntry.bridge_id == bridge_id,
                CrossBotExperimentEntry.assignment_type.in_(["canary", "propagated"]),
                CrossBotExperimentEntry.outcome_measured_at >= cutoff,
            )
        )
        variant_ids = [row[0] for row in entry_variant_ids.all()]

        if not variant_ids:
            return 0.0

        cost = await session.scalar(
            select(func.coalesce(func.sum(AiCostLog.cost), 0.0)).where(
                AiCostLog.experiment_variant_id.in_(variant_ids),
                AiCostLog.created_at >= cutoff,
            )
        )
        return float(cost or 0.0)


async def check_bridge_guardrails(bridge_id: int, db_cfg) -> GuardrailResult:
    """Evaluate cost/outcome guardrails per bridge (spec §11.4)."""

    sm = src.database.get_sessionmaker(db_cfg)
    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        if not bridge or not bridge.guardrail_enabled:
            return GuardrailResult(paused=False, bridge_id=bridge_id)

        # Cost guardrail: bridge cost > multiplier * (control cost for source template experiment)
        window_cost = await calc_bridge_cost(bridge_id, db_cfg, hours=1)

        if window_cost > 0:
            # Find the running cross-template experiment for this bridge's source_template
            exp_result = await session.execute(
                select(Experiment).where(
                    Experiment.cross_template_enabled.is_(True),
                    Experiment.source_template == bridge.source_template,
                    Experiment.status == "running",
                )
            )
            exp = exp_result.scalars().first()

            control_cost = 0.0
            if exp:
                # Get control variant for this experiment
                control_variant = await session.execute(
                    select(ExperimentVariant).where(
                        ExperimentVariant.experiment_id == exp.id,
                        ExperimentVariant.is_control.is_(True),
                    )
                )
                control_variant = control_variant.scalars().first()
                if control_variant:
                    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
                    control_cost_result = await session.scalar(
                        select(func.coalesce(func.sum(AiCostLog.cost), 0.0)).where(
                            AiCostLog.experiment_id == exp.id,
                            AiCostLog.experiment_variant_id == control_variant.id,
                            AiCostLog.created_at >= cutoff,
                        )
                    )
                    control_cost = float(control_cost_result or 0.0)

            # Check if bridge cost exceeds multiplier * control cost
            if control_cost > 0 and window_cost > bridge.guardrail_cost_multiplier * control_cost:
                return GuardrailResult(
                    paused=True,
                    reason=f"bridge_cost_threshold: {window_cost:.2f} > {bridge.guardrail_cost_multiplier}x control ({control_cost:.2f})",
                    bridge_id=bridge_id,
                )

            # Outcome-p threshold check: examine recent entry outcome_status
            cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
            failed = await session.scalar(
                select(func.count(CrossBotExperimentEntry.id)).where(
                    CrossBotExperimentEntry.bridge_id == bridge_id,
                    CrossBotExperimentEntry.outcome_status.in_(["failed", "worsened"]),
                    CrossBotExperimentEntry.outcome_measured_at >= cutoff,
                )
            )
            total = await session.scalar(
                select(func.count(CrossBotExperimentEntry.id)).where(
                    CrossBotExperimentEntry.bridge_id == bridge_id,
                    CrossBotExperimentEntry.outcome_measured_at >= cutoff,
                )
            )
            if total and (failed or 0) / total >= bridge.guardrail_outcome_p_threshold:
                return GuardrailResult(
                    paused=True,
                    reason=f"bridge_outcome_threshold: {(failed or 0)}/{total} failed",
                    bridge_id=bridge_id,
                )

    return GuardrailResult(paused=False, bridge_id=bridge_id)
