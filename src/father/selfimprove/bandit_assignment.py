"""Bandit assignment engine (SI-5 v2 §3.5/3.6/3.5)."""
from __future__ import annotations

import hashlib
import os
import random

from sqlalchemy import select

import src.database
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_selectors import (
    contextual_select,
    thompson_binary_select,
    thompson_gaussian_select,
    ucb1_select,
    ucb_tuned_select,
)
from src.father.selfimprove.bandit_state import get_bandit_state
from src.father.selfimprove.guardrails import check_guardrails
from src.father.selfimprove.optimizer_assignment import optimizer_enabled
from src.models.father import (
    BotRegistry,
    Experiment,
    ExperimentVariant,
)

__all__ = ["get_variant_for_request"]


def _ab_enabled() -> bool:
    return os.environ.get("ABTEST_BANDIT_ENABLED", "false").lower() == "true"


async def _resolve_template(sm, bot_id: str, fallback: str) -> str:
    """Resolve a bot's template from BotRegistry, falling back to the provided template."""
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry.template).where(
                BotRegistry.bot_id == bot_id, BotRegistry.is_active.is_(True)
            )
        )
        template = result.scalar_one_or_none()
    return template if template else fallback


async def _select_experiment(sm, template: str, intent: str):
    """Select the running experiment most relevant for this request."""
    async with sm() as session:
        result = await session.execute(
            select(Experiment).where(Experiment.status == "running")
        )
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


async def _get_variants_for_experiment(exp_id: int, sm):
    """Get all variants for an experiment."""
    from sqlalchemy import select

    result = await sm.execute(
        select(sm.registry.mapped_classes["ExperimentVariant"]).where(
            "experiment_id == :exp_id"
        ).params(exp_id=exp_id)
    )
    return list(result.scalars().all())


def _hash_to_float(key: str) -> float:
    """Deterministically hash a string to a float in [0, 1)."""
    h = hashlib.md5(key.encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


async def _select_variant_by_weight(variants: list, rand: float):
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


async def _get_template_bot_count(template: str) -> int:
    from src.config import DatabaseConfig
    from src.models.father import BotRegistry
    sm = src.database.get_sessionmaker(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"))
    async with sm():
        from sqlalchemy import select

        from src.models.father import BotRegistry
        return len((await sm().execute(
            select(BotRegistry).where(BotRegistry.template == template)
        )).scalars().all())


async def get_variant_for_request(
    bot_id: str,
    user_id: str,
    session_id: str,
    template: str,
    intent: str,
    db_cfg: "DatabaseConfig | None" = None,
) -> "ExperimentVariant | None":
    """
    Hybrid assignment: bot-level > template-level > user/session-level.
    Also applies holdout and ramp. The bot's template is resolved from
    BotRegistry when available.
    """
    if not _ab_enabled():
        return None  # Bandit globally disabled, fall back to v1

    from src.config import DatabaseConfig

    # Check global feature flag first
    if not _ab_enabled():
        return None  # Bandit globally disabled, fall back to v1

    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    # Resolve the bot's actual template from BotRegistry when registered.
    await _resolve_template(sm, bot_id, template)

    # Select the running experiment most relevant for this request.
    exp = await _select_experiment(sm, template, intent)
    if exp is None:
        return None

    exp_id = exp.id

    # Check holdout
    if exp.holdout_percentage > 0:
        holdout_key = f"{exp.id}:{bot_id}:{user_id}:{session_id}"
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

    # Optimizer override layer (SI-6): only active when OPTIMIZER_ENABLED=true.
    # Off by default; shadow mode resolves config without changing variant selection.
    if optimizer_enabled():
        from src.father.selfimprove import optimizer_assignment
        _optimizer_context = await optimizer_assignment.select_optimizer_variant(db_cfg, exp, template, intent)
        # Materialize provider-aware route from optimizer context (A20)
        model = _optimizer_context.get("model")
        if model:
            from src.father.selfimprove.model_registry import get_route_descriptor
            _optimizer_route = await get_route_descriptor(db_cfg, model)
        else:
            _optimizer_route = None

    # Check if bandit is enabled for this experiment
    if not exp.bandit_enabled:
        # Fall back to v1 fixed-weight assignment
        return await _v1_get_variant(exp.id, None, None, None, None, None)

    # BANDIT IS ENABLED - use bandit allocation
    return await _bandit_get_variant(exp, bot_id, user_id, session_id, template, intent, db_cfg, _optimizer_route)


async def _v1_get_variant(exp_id: int, bot_id: str, user_id: str, session_id: str, template: str, intent: str):
    """Legacy v1 fixed-weight assignment."""
    from sqlalchemy import select

    sm = src.database.get_sessionmaker(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"))
    async with sm():
        from sqlalchemy import select
        variants = (await sm().execute(
            select(sm.registry.mapped_classes["ExperimentVariant"]).where(
                "experiment_id == :exp_id"
            ).params(exp_id=exp_id)
        )).scalars().all()

        if not variants:
            return None

        total_weight = sum(v.weight for v in variants)
        if total_weight <= 0:
            return None

        import hashlib
        assignment_key = f"{exp_id}:{bot_id}:{user_id}:{session_id}"
        h = hashlib.md5(assignment_key.encode()).hexdigest()
        rand = int(h[:8], 16) / 0xFFFFFFFF

        threshold = rand * total_weight
        cumulative = 0.0
        for v in variants:
            cumulative += v.weight
            if threshold < cumulative:
                return v
        return variants[-1]


async def _bandit_get_variant(exp, bot_id, user_id, session_id, template, intent, db_cfg, optimizer_route: dict | None = None):
    """Get variant using bandit allocation."""
    from sqlalchemy import select

    from src.config import DatabaseConfig
    from src.models.father import ExperimentVariant

    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    # Get bandit state for all variants in this experiment
    async with sm() as session:
        variants = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
        )).scalars().all()

    if not variants:
        return None

    # Guardrail check BEFORE bandit selection
    gr = await check_guardrails(exp.id)
    if gr.paused:
        # Experiment paused by guardrail - return control variant
        for v in variants:
            if v.is_control:
                return v
        return variants[0]

    # Burn-in enforcement: force exploration if any variant has < burn_in_pulls
    burn_in_pulls = exp.burn_in_pulls or 20
    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp.id, v.id)
            # None state means 0 pulls, which is < burn_in_pulls
            pulls = state.ucb_n_pulls if state is not None else 0
            if pulls < burn_in_pulls:
                return random.choice(variants)

    # Determine bandit type
    bandit_type = exp.bandit_type or "thompson_binary"

    if bandit_type == "thompson_binary":
        return await thompson_binary_select(exp.id, variants, exp.bandit_config or {}, db_cfg)
    elif bandit_type == "thompson_gaussian":
        return await thompson_gaussian_select(exp.id, variants, db_cfg)
    elif bandit_type == "ucb1":
        return await ucb1_select(exp.id, variants, db_cfg)
    elif bandit_type == "ucb_tuned":
        return await ucb_tuned_select(exp.id, variants, db_cfg)
    elif bandit_type == "contextual":
        return await contextual_select(exp.id, variants, bot_id, user_id, session_id, template, intent, db_cfg)

    return None

