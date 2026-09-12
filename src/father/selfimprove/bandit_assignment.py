"""Bandit assignment engine (SI-5 v2 §3.5/3.6/3.5)."""
from __future__ import annotations

import hashlib
import os
import random

import numpy as np
from sqlalchemy import select

from src.config import DatabaseConfig
import src.database
from src.father.selfimprove.bandit_allocator import (
    thompson_sample_binary,
    thompson_sample_gaussian,
    ucb1_score,
    ucb_tuned_score,
    contextual_sample,
    build_context_vector,
)
from src.father.selfimprove.bandit_state import get_bandit_state
from src.father.selfimprove.guardrails import check_guardrails
from src.father.selfimprove.optimizer_assignment import optimizer_enabled
from src.models.father import (
    BanditAllocationLog,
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
    async with sm() as session:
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
    resolved_template = await _resolve_template(sm, bot_id, template)

    # Select the running experiment most relevant for this request.
    sm = src.database.get_sessionmaker(None)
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
        _optimizer_context = await optimizer_assignment.select_optimizer_variant(None, exp, template, intent)
        # Shadow-mode note: future Task (Phase 4 extension) will materialize
        # an ExperimentVariant/BanditState for (prompt_version, model) and select via bandit.
        # For now resolve config and continue; variant selection proceeds normally.

    # Check if bandit is enabled for this experiment
    if not exp.bandit_enabled:
        # Fall back to v1 fixed-weight assignment
        return await _v1_get_variant(exp.id, None, None, None, None, None)

    # BANDIT IS ENABLED - use bandit allocation
    return await _bandit_get_variant(exp, bot_id, user_id, session_id, template, intent, db_cfg)


async def _v1_get_variant(exp_id: int, bot_id: str, user_id: str, session_id: str, template: str, intent: str):
    """Legacy v1 fixed-weight assignment."""
    from sqlalchemy import select

    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = src.database.get_sessionmaker(None)
    async with sm() as session:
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


async def _bandit_get_variant(exp, bot_id, user_id, session_id, template, intent, db_cfg):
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
        return await _thompson_binary_select(exp.id, variants, exp.bandit_config or {}, db_cfg)
    elif bandit_type == "thompson_gaussian":
        return await _thompson_gaussian_select(exp.id, variants, db_cfg)
    elif bandit_type == "ucb1":
        return await _ucb1_select(exp.id, variants, db_cfg)
    elif bandit_type == "ucb_tuned":
        return await _ucb_tuned_select(exp.id, variants, db_cfg)
    elif bandit_type == "contextual":
        return await _contextual_select(exp.id, variants, bot_id, user_id, session_id, template, intent, db_cfg)

    return None


async def _thompson_binary_select(exp_id: int, variants, bandit_config: dict, db_cfg):
    import random

    from src.config import DatabaseConfig
    from src.father.selfimprove.bandit_state import get_bandit_state
    from src.models.father import BanditAllocationLog

    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    best_variant = None
    best_sample = -1.0

    # Get prior from bandit_config
    prior_alpha = bandit_config.get("alpha", 1.0)
    prior_beta = bandit_config.get("beta", 1.0)

    async with sm() as session:
        for v in variants:
            # Get or create bandit state for this variant
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None:
                # Sample from prior Beta(alpha, beta)
                sample = random.betavariate(prior_alpha, prior_beta)
            else:
                sample = await thompson_sample_binary(state)

            # Log allocation
            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=sample,
                method="thompson_binary",
                context=None,
            )
            session.add(log)

            if sample > best_sample:
                best_sample = sample
                best_variant = v

        await session.commit()

    return best_variant


async def _thompson_gaussian_select(exp_id: int, variants, db_cfg):
    from src.config import DatabaseConfig
    from src.father.selfimprove.bandit_state import get_bandit_state
    from src.father.selfimprove.bandit_allocator import thompson_sample_gaussian
    from src.models.father import BanditAllocationLog

    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    best_variant = None
    best_sample = float('-inf')

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None:
                # Sample from prior N(0, 1)
                sample = float(np.random.normal(0.0, 1.0))
            else:
                sample = await thompson_sample_gaussian(state)

            # Log allocation
            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=sample,
                method="thompson_gaussian",
                context=None,
            )
            session.add(log)

            if sample > best_sample:
                best_sample = sample
                best_variant = v

        await session.commit()

    return best_variant


async def _ucb1_select(exp_id: int, variants, db_cfg):
    from src.config import DatabaseConfig
    from src.father.selfimprove.bandit_state import get_bandit_state
    from src.father.selfimprove.bandit_allocator import ucb1_score
    from src.models.father import BanditAllocationLog

    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    # Get total pulls across all variants
    total_pulls = 0
    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is not None:
                total_pulls += state.ucb_n_pulls

    best_variant = None
    best_score = float('-inf')

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None or state.ucb_n_pulls == 0:
                # Force exploration for unpulled variants
                score = float('inf')
            else:
                score = await ucb1_score(state, total_pulls)

            # Log allocation
            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=score if score != float('inf') else 0.0,
                method="ucb1",
                context=None,
            )
            session.add(log)

            if score > best_score:
                best_score = score
                best_variant = v

        await session.commit()

    return best_variant


async def _ucb_tuned_select(exp_id: int, variants, db_cfg):
    from src.config import DatabaseConfig
    from src.father.selfimprove.bandit_state import get_bandit_state
    from src.father.selfimprove.bandit_allocator import ucb_tuned_score
    from src.models.father import BanditAllocationLog

    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    # Get total pulls across all variants
    total_pulls = 0
    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is not None:
                total_pulls += state.ucb_n_pulls

    best_variant = None
    best_score = float('-inf')

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None or state.ucb_n_pulls == 0:
                # Force exploration for unpulled variants
                score = float('inf')
            else:
                score = await ucb_tuned_score(state, total_pulls)

            # Log allocation
            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=score if score != float('inf') else 0.0,
                method="ucb_tuned",
                context=None,
            )
            session.add(log)

            if score > best_score:
                best_score = score
                best_variant = v

        await session.commit()

    return best_variant


async def _contextual_select(
    exp_id: int,
    variants,
    bot_id: str,
    user_id: str,
    session_id: str,
    template: str,
    intent: str,
    db_cfg,
):
    from src.config import DatabaseConfig
    from src.father.selfimprove.bandit_state import get_bandit_state
    from src.father.selfimprove.bandit_allocator import contextual_sample, build_context_vector
    from src.models.father import BanditAllocationLog

    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    # Build context vector
    context_vec = await build_context_vector(template, intent, bot_id, user_id, session_id, cfg)

    best_variant = None
    best_sample = float('-inf')

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None:
                # Not initialized - return random
                sample = float(np.random.normal(0.0, 1.0))
            else:
                sample = await contextual_sample(state, context_vec)

            # Log allocation with context
            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=sample,
                method="contextual",
                context=context_vec.tolist() if isinstance(context_vec, np.ndarray) else context_vec,
            )
            session.add(log)

            if sample > best_sample:
                best_sample = sample
                best_variant = v

        await session.commit()

    return best_variant
