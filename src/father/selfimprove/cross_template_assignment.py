"""Cross-template aware variant selection (SI-5 v2-4 §3.1, §3.2, §11.1)."""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.father.selfimprove.assignment import _hash_to_float, _select_variant_by_weight
from src.models.father import CrossBotExperimentEntry, CrossTemplateBridge, ExperimentVariant

if TYPE_CHECKING:
    from src.models.father import Experiment

logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


async def _check_bridge_capacity(bridge: CrossTemplateBridge) -> bool:
    """Check if bridge can accept another experiment/request (spec §11.1)."""
    if bridge.current_experiments >= bridge.max_concurrent_experiments:
        return False
    return True


async def _record_cross_template_assignment(
    exp_id: int,
    variant_id: int,
    bridge_id: int,
    template: str,
    assignment_type: str,
    bucket: str | None,
) -> CrossBotExperimentEntry:
    """Create a cross-template assignment entry (spec §3.2 final step)."""
    return CrossBotExperimentEntry(
        experiment_id=exp_id,
        variant_id=variant_id,
        bridge_id=bridge_id,
        template=template,
        assignment_type=assignment_type,
        bucket=bucket,
    )


async def _get_cross_template_variant(
    exp: Experiment,
    source_template: str,
    bot_id: str,
    user_id: str,
    session_id: str,
    intent: str,
    session: AsyncSession,
    db_cfg,
) -> ExperimentVariant | None:
    """Select variant for a cross-template experiment (spec §3.2)."""
    if not exp.target_templates:
        return None

    result = await session.execute(
        select(CrossTemplateBridge).where(
            CrossTemplateBridge.source_template == source_template,
            CrossTemplateBridge.status.in_(["active", "canary"]),
            CrossTemplateBridge.target_template.in_(exp.target_templates),
        )
    )
    bridges = list(result.scalars().all())
    if not bridges:
        return None

    bridge = max(bridges, key=lambda b: b.similarity_score or 0)

    # Capacity check (spec §11.1)
    if not await _check_bridge_capacity(bridge):
        return None

    # Canary holdout (spec §3.2 lines 301-304)
    if bridge.status == "canary" and bridge.canary_percentage > 0:
        canary_key = f"{exp.id}:bridge:{bridge.id}:{user_id}:{session_id}"
        if _hash_to_float(canary_key) >= bridge.canary_percentage:
            return None  # in holdout -> fall through to standard assignment

    target_template = bridge.target_template

    # Determine variant name: cohort_allocation per-target, else control for same template
    target_variant_name = None
    if exp.cohort_allocation:
        target_variant_name = exp.cohort_allocation.get(target_template, {}).get("variant")
    if not target_variant_name and target_template == source_template:
        target_variant_name = exp.traffic_allocation.get("control")

    if not target_variant_name:
        variants = list(
            (
                await session.execute(
                    select(ExperimentVariant).where(
                        ExperimentVariant.experiment_id == exp.id
                    )
                )
            ).scalars().all()
        )
        if not variants:
            return None
        rand = _hash_to_float(f"{exp.id}:{bot_id}:{user_id}:{session_id}")
        variant = _select_variant_by_weight(variants, rand)
    else:
        variant = await session.scalar(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp.id,
                ExperimentVariant.name == target_variant_name,
            )
        )

    if variant:
        entry = await _record_cross_template_assignment(
            exp.id, variant.id, bridge.id, target_template, bridge.status, f"b{bot_id}:{user_id}"
        )
        session.add(entry)
    return variant


async def get_variant_for_request_cross_template(
    sm: async_sessionmaker,
    bot_id: str,
    user_id: str,
    session_id: str,
    template: str,
    intent: str,
    db_cfg,
) -> ExperimentVariant | None:
    """Top-level cross-template aware selection (spec §3.1)."""
    if not _env_bool("CROSS_TEMPLATE_EXPERIMENTS", False):
        return None

    from src.father.selfimprove.assignment import _resolve_template, _select_experiment

    resolved_template = await _resolve_template(sm, bot_id, template)
    exp = await _select_experiment(sm, resolved_template, intent)
    if not exp or not exp.cross_template_enabled:
        return None

    if exp.holdout_percentage > 0:
        if _hash_to_float(f"{exp.id}:holdout:{bot_id}:{user_id}:{session_id}") < exp.holdout_percentage:
            return None

    async with sm() as session:
        variant = await _get_cross_template_variant(
            exp, resolved_template, bot_id, user_id, session_id, intent, session, db_cfg
        )
        if variant:
            await session.commit()
        return variant
