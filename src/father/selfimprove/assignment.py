from __future__ import annotations

import os
import hashlib

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.cohort_assignment import get_cohort_variant
from src.father.selfimprove.cohort_registry import resolve_cohort_precedence
from src.models import (
    BotRegistry,
    Experiment,
    ExperimentAssignment,
    ExperimentVariant,
)


async def _resolve_template(sm: async_sessionmaker, bot_id: str, fallback: str) -> str:
    """Resolve a bot's template from BotRegistry, falling back to the provided template."""
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry.template).where(
                BotRegistry.bot_id == bot_id, BotRegistry.is_active.is_(True)
            )
        )
        template = result.scalar_one_or_none()
    return template if template else fallback


async def _select_experiment(
    sm: async_sessionmaker, template: str, intent: str
) -> Experiment | None:
    """Select the running experiment for a request.

    Preference order (most-to-least specific):
    1. Running experiment whose name matches the resolved template.
    2. Running experiment whose name/type hints at the intent.
    3. Most recent running experiment (fallback).
    """
    async with sm() as session:
        result = await session.execute(select(Experiment).where(Experiment.status == "running"))
        running = list(result.scalars().all())

    if not running:
        return None

    running.sort(key=lambda e: e.id or 0, reverse=True)
    for exp in running:
        if exp.name and exp.name.lower() == template.lower():
            return exp
    for exp in running:
        if intent and exp.name and intent.lower() in exp.name.lower():
            return exp
    return running[0]


async def _get_variants_for_experiment(
    exp_id: int, sm: async_sessionmaker
) -> list[ExperimentVariant]:
    """Get all variants for an experiment."""
    async with sm() as session:
        result = await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
        )
        return list(result.scalars().all())


def _hash_to_float(key: str) -> float:
    """Deterministically hash a string to a float in [0, 1)."""
    h = hashlib.md5(key.encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


def _select_variant_by_weight(
    variants: list[ExperimentVariant], rand: float
) -> ExperimentVariant | None:
    """Select a variant based on weights."""
    if not variants:
        return None
    total_weight = sum(v.weight for v in variants)
    if total_weight <= 0:
        return None
    threshold = rand * total_weight
    cumulative = 0.0
    for v in variants:
        cumulative += v.weight
        if threshold < cumulative:
            return v
    return variants[-1]


from src.father.selfimprove.cross_template_assignment import (  # noqa: E402
    get_variant_for_request_cross_template,
)


async def get_bot_assignment(exp_id: int, bot_id: str) -> ExperimentVariant | None:
    """Get bot-level assignment for an experiment."""
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        result = await session.execute(
            select(ExperimentAssignment, ExperimentVariant)
            .join(ExperimentVariant, ExperimentAssignment.variant_id == ExperimentVariant.id)
            .where(
                ExperimentAssignment.experiment_id == exp_id,
                ExperimentAssignment.assignment_type == "bot",
                ExperimentAssignment.assignment_key == bot_id,
            )
        )
        row = result.first()
        if row:
            return row[1]
        return None


async def get_template_assignment(exp_id: int, template: str) -> ExperimentVariant | None:
    """Get template-level assignment for an experiment."""
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        result = await session.execute(
            select(ExperimentAssignment, ExperimentVariant)
            .join(ExperimentVariant, ExperimentAssignment.variant_id == ExperimentVariant.id)
            .where(
                ExperimentAssignment.experiment_id == exp_id,
                ExperimentAssignment.assignment_type == "template",
                ExperimentAssignment.assignment_key == template,
            )
        )
        row = result.first()
        if row:
            return row[1]
        return None


async def get_user_assignment(
    exp_id: int, user_id: str, session_id: str
) -> ExperimentVariant | None:
    """Get user/session-level assignment for an experiment."""
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    assignment_key = f"{user_id}:{session_id}"
    async with sm() as session:
        result = await session.execute(
            select(ExperimentAssignment, ExperimentVariant)
            .join(ExperimentVariant, ExperimentAssignment.variant_id == ExperimentVariant.id)
            .where(
                ExperimentAssignment.experiment_id == exp_id,
                ExperimentAssignment.assignment_type == "user",
                ExperimentAssignment.assignment_key == assignment_key,
            )
        )
        row = result.first()
        if row:
            return row[1]
        return None


async def assign_entity(
    exp_id: int,
    variant_id: int,
    assignment_type: str,
    assignment_key: str,
) -> ExperimentAssignment:
    """Create or update an entity assignment."""
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        existing = await session.execute(
            select(ExperimentAssignment).where(
                ExperimentAssignment.experiment_id == exp_id,
                ExperimentAssignment.assignment_type == assignment_type,
                ExperimentAssignment.assignment_key == assignment_key,
            )
        )
        assignment = existing.scalar_one_or_none()
        if assignment:
            assignment.variant_id = variant_id
        else:
            assignment = ExperimentAssignment(
                experiment_id=exp_id,
                variant_id=variant_id,
                assignment_type=assignment_type,
                assignment_key=assignment_key,
            )
            session.add(assignment)
        await session.commit()
        await session.refresh(assignment)
        return assignment


async def get_variant_for_request(
    bot_id: str,
    user_id: str,
    session_id: str,
    template: str,
    intent: str,
    *,
    db_cfg: DatabaseConfig | None = None,
) -> ExperimentVariant | None:
    """
    Hybrid assignment: bot-level > template-level > cohort-level > user/session-level.
    Also applies holdout and ramp. The bot's template is resolved from
    BotRegistry when available.
    """
    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = get_sessionmaker(cfg)

    # Resolve the bot's actual template from BotRegistry when registered.
    resolved_template = await _resolve_template(sm, bot_id, template)

    # Select the running experiment most relevant for this request.
    exp = await _select_experiment(sm, resolved_template, intent)
    if exp is None:
        return None

    exp_id = exp.id

    # Cross-template path (SI-5 v2-4): enabled experiments route via bridges first
    if exp and exp.cross_template_enabled:
        ct_variant = await get_variant_for_request_cross_template(
            sm, bot_id, user_id, session_id, resolved_template, intent, db_cfg
        )
        if ct_variant:
            return ct_variant

    # Bandit path (SI-5 v2-1): bandit experiments use bandit allocation
    if exp.bandit_enabled and os.environ.get("ABTEST_BANDIT_ENABLED", "false").lower() == "true":
        from src.father.selfimprove.bandit_assignment import get_variant_for_request
        bv = await get_variant_for_request(
            bot_id, user_id, session_id, resolved_template, intent, db_cfg
        )
        if bv:
            return bv

    # Check holdout
    if exp.holdout_percentage > 0:
        holdout_key = f"{exp_id}:{bot_id}:{user_id}:{session_id}"
        holdout_hash = _hash_to_float(holdout_key)
        if holdout_hash < exp.holdout_percentage:
            return None

    # Check ramp
    if exp.ramp_config and isinstance(exp.ramp_config, dict):
        ramp_pct = exp.ramp_config.get("percentage", 1.0)
        if ramp_pct < 1.0:
            ramp_key = f"{exp_id}:ramp:{bot_id}:{user_id}:{session_id}"
            ramp_hash = _hash_to_float(ramp_key)
            if ramp_hash >= ramp_pct:
                return None

    # Priority 1: Bot-level assignment
    bot_variant = await get_bot_assignment(exp_id, bot_id)
    if bot_variant:
        return bot_variant

    # Priority 2: Template-level assignment
    template_variant = await get_template_assignment(exp_id, resolved_template)
    if template_variant:
        return template_variant

    # Priority 3: Cohort-level assignment (NEW)
    if exp.cohort_enabled:
        cohort_name = await resolve_cohort_precedence(int(user_id), cfg)
        if cohort_name:
            # Check per-cohort holdout
            alloc = exp.cohort_allocation.get(cohort_name, {})
            if alloc.get("holdout", 0) > 0:
                holdout_key = f"{exp_id}:cohort:{cohort_name}:{user_id}:{session_id}"
                if _hash_to_float(holdout_key) < alloc["holdout"]:
                    return None

            cohort_variant = await get_cohort_variant(sm, exp, cohort_name)
            if cohort_variant:
                # Persist cohort assignment
                await assign_entity(exp_id, cohort_variant.id, "cohort", cohort_name)
                return cohort_variant

    # Priority 4: User/session-level assignment
    user_variant = await get_user_assignment(exp_id, user_id, session_id)
    if user_variant:
        return user_variant

    # No persistent assignment - assign based on traffic allocation
    variants = await _get_variants_for_experiment(exp_id, sm)
    if not variants:
        return None

    # Use deterministic hash for consistent assignment
    assignment_key = f"{exp_id}:{bot_id}:{user_id}:{session_id}:{template}"
    rand = _hash_to_float(assignment_key)

    # Apply traffic allocation if configured
    if exp.traffic_allocation and isinstance(exp.traffic_allocation, dict):
        allocated_variants = [v for v in variants if v.name in exp.traffic_allocation]
        if allocated_variants:
            total_alloc = sum(exp.traffic_allocation.get(v.name, 0) for v in allocated_variants)
            if total_alloc > 0:
                threshold = rand
                cumulative = 0.0
                for v in allocated_variants:
                    weight = exp.traffic_allocation.get(v.name, 0) / total_alloc
                    cumulative += weight
                    if threshold < cumulative:
                        await assign_entity(exp_id, v.id, "user", f"{user_id}:{session_id}")
                        return v
                return allocated_variants[-1]

    # Fall back to variant weights
    selected = _select_variant_by_weight(variants, rand)
    if selected:
        await assign_entity(exp_id, selected.id, "user", f"{user_id}:{session_id}")
    return selected
