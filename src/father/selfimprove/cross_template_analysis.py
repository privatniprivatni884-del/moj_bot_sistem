"""Cross-template result aggregation (SI-5 v2-4 §4)."""
import logging

from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.selfimprove.analysis import (
    ExperimentResults,
    VariantMetrics,
    aggregate_results,
    compute_variant_metrics,
)

logger = logging.getLogger(__name__)


async def aggregate_results_by_template(
    exp_id: int, template: str, window_days: int = 7, db_cfg=None
) -> ExperimentResults:
    """Per-template aggregation of experiment results (spec §4.1)."""
    from src.models.father import CrossBotExperimentEntry, Experiment, ExperimentVariant
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp:
            return ExperimentResults(experiment_id=exp_id, window_days=window_days, variants=[])

        # Get variants for the experiment
        variants = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
        )).scalars().all()

        # Get cross-template entries for this template
        entries = (await session.execute(
            select(CrossBotExperimentEntry).where(
                CrossBotExperimentEntry.experiment_id == exp_id,
                CrossBotExperimentEntry.template == template,
            )
        )).scalars().all()

        entry_variants = {e.variant_id for e in entries if e.variant_id is not None}
        variant_metrics = []
        for v in variants:
            # If template has entries, use entry sample; otherwise fall back to compute_variant_metrics
            if v.id in entry_variants or not entries:
                metrics = await compute_variant_metrics(exp_id, v.id, window_days, db_cfg)
                variant_metrics.append(metrics)
            else:
                variant_metrics.append(
                    VariantMetrics(
                        experiment_id=exp_id, variant_id=v.id, variant_name=v.name,
                        is_control=v.is_control, window_days=window_days, sample_size=0,
                        question_reduction_rate=None, p_value=None, outcome_status=None,
                        cost_per_interaction=None, tokens_per_interaction=None, success_rate=None,
                    )
                )
        return ExperimentResults(experiment_id=exp_id, window_days=window_days, variants=variant_metrics)


async def compute_cross_template_metrics(exp_id: int, window_days: int, db_cfg) -> dict:
    """Compute cross-template specific metrics (spec §4.2)."""
    from src.models.father import CrossBotExperimentEntry, CrossTemplateBridge, Experiment
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp or not exp.cross_template_enabled:
            return {}

        entries = (await session.execute(
            select(CrossBotExperimentEntry).where(CrossBotExperimentEntry.experiment_id == exp_id)
        )).scalars().all()

        canary_metrics = {}
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.source_template == exp.template,
                CrossTemplateBridge.status.in_(["canary", "active"]),
            )
        )
        for bridge in bridges.scalars().all():
            canary_entries = [
                e for e in entries
                if e.assignment_type == "canary" and e.template == bridge.target_template
            ]
            if canary_entries:
                canary_metrics[bridge.target_template] = {
                    "canary_percentage": bridge.canary_percentage,
                    "entries_count": len(canary_entries),
                    "answered": sum(1 for e in canary_entries if e.outcome_status == "answered"),
                    "unanswered": sum(1 for e in canary_entries if e.outcome_status == "unanswered"),
                }

        propagated_variants: dict[str, set[int]] = {}
        for entry in entries:
            if entry.assignment_type == "propagated":
                propagated_variants.setdefault(entry.template, set()).add(entry.variant_id)

        return {
            "canary_metrics": canary_metrics,
            "propagated_variants": {k: list(v) for k, v in propagated_variants.items()},
            "total_propagated_entries": sum(len(v) for v in propagated_variants.values()),
        }


async def aggregate_results_cross_template(
    exp_id: int, window_days: int = 7, db_cfg=None
) -> dict:
    """Cross-template result aggregation (spec §4.1)."""
    from src.models.father import Experiment
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if not exp:
            return {}
        if not exp.cross_template_enabled:
            return {
                "source_template": await aggregate_results(exp_id, window_days, db_cfg),
                "target_templates": {},
                "cross_template": {},
            }
        results = {"source_template": None, "target_templates": {}, "cross_template": {}}
        results["source_template"] = await aggregate_results_by_template(
            exp.id, exp.template, window_days, db_cfg
        )
        if exp.target_templates:
            for target in exp.target_templates:
                results["target_templates"][target] = await aggregate_results_by_template(
                    exp.id, target, window_days, db_cfg
                )
        results["cross_template"] = await compute_cross_template_metrics(exp_id, window_days, db_cfg)
        return results
