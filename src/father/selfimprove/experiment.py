"""Experiment CRUD + Bandit config + lifecycle (SI-5 v2)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.selfimprove.cross_template_experiment import (
    conclude_experiment_with_bridges,
    pause_experiment_with_bridges,
    resume_experiment_with_bridges,
    start_experiment_with_bridges,
)
from src.father.selfimprove.power_agent import (
    interpret_experiment_result,
    suggest_experiment_design,
)
from src.models.father import Experiment, ExperimentVariant

VALID_BANDIT_TYPES = {"thompson_binary", "thompson_gaussian", "ucb1", "ucb_tuned", "contextual"}
VALID_REWARD_TYPES = {"binary", "continuous", "cost"}

logger = logging.getLogger(__name__)


def _validate_bandit_config(bandit_type: str, bandit_config: dict) -> None:
    """Validate bandit_config structure matches bandit_type."""
    if bandit_type == "thompson_binary":
        required = {"alpha", "beta"}
        missing = required - set(bandit_config.keys())
        if missing:
            raise ValueError(f"thompson_binary requires {missing}")
    elif bandit_type == "thompson_gaussian":
        required = {"mu", "sigma"}
        missing = required - set(bandit_config.keys())
        if missing:
            raise ValueError(f"thompson_gaussian requires {missing}")
    elif bandit_type in ("ucb1", "ucb_tuned"):
        # No required config for UCB
        pass
    elif bandit_type == "contextual":
        required = {"contextual_dim", "contextual_lambda"}
        missing = required - set(bandit_config.keys())
        if missing:
            raise ValueError(f"contextual requires {missing}")
    else:
        raise ValueError(f"Unknown bandit_type: {bandit_type}")


async def validate_bandit_config(
    bandit_type: str, bandit_config: dict, bandit_reward_type: str
) -> None:
    """Validate bandit configuration matches type."""
    if bandit_type not in VALID_BANDIT_TYPES:
        raise ValueError(f"Invalid bandit_type: {bandit_type}. Must be one of {VALID_BANDIT_TYPES}")
    if bandit_type not in ["ucb1", "ucb_tuned"] and not bandit_config:
        raise ValueError(f"bandit_config required for {bandit_type}")
    _validate_bandit_config(bandit_type, bandit_config)

    if bandit_reward_type not in VALID_REWARD_TYPES:
        raise ValueError(f"Invalid bandit_reward_type: {bandit_reward_type}")


async def create_experiment(db_cfg, data: dict) -> Any:
    """Create experiment with bandit config validation and power analysis config."""
    bandit_enabled = data.get("bandit_enabled", False)
    bandit_type = data.get("bandit_type")
    bandit_config = data.get("bandit_config", {})
    bandit_reward_type = data.get("bandit_reward_type", "binary")
    created_by = data.get("created_by")

    if bandit_enabled:
        if not bandit_type:
            raise ValueError("bandit_type required when bandit_enabled=true")
        await validate_bandit_config(bandit_type, bandit_config, bandit_reward_type)

    # Power analysis config: use provided or generate default via placeholder
    power_config = data.get("power_config")
    if power_config is None:
        template = data.get("template")
        if template:
            # Placeholder: suggest design based on template
            power_config = await suggest_experiment_design(db_cfg, template=template)

    cfg = db_cfg
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = Experiment(
            name=data["name"],
            template=data.get("template"),
            variant_type=data["variant_type"],
            traffic_allocation=data.get("traffic_allocation", {}),
            holdout_percentage=data.get("holdout_percentage", 0.05),
            status="draft",
            bandit_enabled=bandit_enabled,
            bandit_type=bandit_type,
            bandit_config=bandit_config,
            bandit_reward_type=bandit_reward_type,
            burn_in_pulls=data.get("burn_in_pulls", 10),
            exploitation_threshold=data.get("exploitation_threshold", 0.95),
            created_by=created_by,
            power_config=power_config,
        )
        session.add(exp)
        await session.flush()

        # Add variants if provided
        variants_data = data.get("variants", [])
        if not variants_data:
            raise ValueError("at least one variant is required")

        # Validate that exactly one control variant exists
        control_variants = [v for v in variants_data if v.get("is_control", False)]
        if len(control_variants) != 1:
            raise ValueError("exactly one control variant (is_control=true) is required")

        for v in variants_data:
            session.add(
                ExperimentVariant(
                    experiment_id=exp.id,
                    name=v["name"],
                    config=v.get("config", {}),
                    weight=v.get("weight", 1.0),
                    is_control=v.get("is_control", False),
                )
            )

        # Cross-template fields
        cross_template_enabled = bool(data.get("cross_template_enabled", False))
        exp.cross_template_enabled = cross_template_enabled
        if cross_template_enabled:
            exp.source_template = data.get("source_template")
            exp.target_templates = data.get("target_templates") or []
            exp.bridge_strategy = data.get("bridge_strategy")
            exp.propagation_mode = data.get("propagation_mode")

        await session.commit()
        await session.refresh(exp)
        return exp


async def start_experiment(db_cfg, exp_id: int, actor: str | None = None) -> None:
    """Start experiment - activate bandit if enabled."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        exp.status = "running"
        if actor:
            exp.started_by = actor
            exp.started_at = datetime.now(timezone.utc)
        if exp.bandit_enabled:
            # Initialize bandit state for each variant with priors from config
            # Only initialize if state doesn't already exist (preserves state on resume)
            from src.father.selfimprove.bandit_state import get_bandit_state, upsert_bandit_state
            from src.models.father import ExperimentVariant

            variants = (
                (
                    await session.execute(
                        select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
                    )
                )
                .scalars()
                .all()
            )
            bandit_config = exp.bandit_config or {}
            bandit_type = exp.bandit_type
            for v in variants:
                existing = await get_bandit_state(db_cfg, exp.id, v.id, session=session)
                if existing is not None:
                    # Bandit state already exists - preserve it (resume case)
                    continue
                if bandit_type == "thompson_binary":
                    alpha = bandit_config.get("alpha", 1.0)
                    beta = bandit_config.get("beta", 1.0)
                    await upsert_bandit_state(
                        db_cfg,
                        exp.id,
                        v.id,
                        alpha=alpha,
                        beta=beta,
                        pulls=0,
                        rewards=0.0,
                        session=session,
                    )
                elif bandit_type == "thompson_gaussian":
                    mu = bandit_config.get("mu", 0.0)
                    sigma = bandit_config.get("sigma", 1.0)
                    await upsert_bandit_state(
                        db_cfg, exp.id, v.id, mu=mu, sigma2=sigma * sigma, n_obs=0, session=session
                    )
                elif bandit_type in ("ucb1", "ucb_tuned"):
                    await upsert_bandit_state(
                        db_cfg, exp.id, v.id, ucb_sum_rewards=0.0, ucb_n_pulls=0, session=session
                    )
                elif bandit_type == "contextual":
                    contextual_dim = bandit_config.get("contextual_dim", 26)
                    contextual_lambda = bandit_config.get("contextual_lambda", 1.0)
                    import numpy as np

                    a_matrix = contextual_lambda * np.eye(contextual_dim).tolist()
                    b = np.zeros(contextual_dim).tolist()
                    await upsert_bandit_state(
                        db_cfg, exp.id, v.id, contextual_A=a_matrix, contextual_b=b, session=session
                    )
        await session.commit()

    # Cross-template bridge activation (SI-5 v2-4)
    if exp.cross_template_enabled:
        try:
            await start_experiment_with_bridges(db_cfg, exp.id)
        except Exception as e:
            logger.warning(f"Bridge activation for exp {exp.id} failed: {e}")


async def pause_experiment(db_cfg, exp_id: int, actor: str | None = None) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        exp.status = "paused"
        if actor:
            exp.paused_by = actor
            exp.paused_at = datetime.now(timezone.utc)
        await session.commit()

    # Cross-template bridge drain (SI-5 v2-4 §11.2)
    if exp.cross_template_enabled:
        try:
            await pause_experiment_with_bridges(db_cfg, exp.id)
        except Exception as e:
            logger.warning(f"Bridge drain for exp {exp.id} failed: {e}")


async def resume_experiment(db_cfg, exp_id: int, actor: str | None = None) -> None:
    """Resume paused experiment - resume bandit from saved state."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        if exp.status != "paused":
            raise ValueError(f"Experiment {exp_id} is not paused")
        exp.status = "running"
        # Bandit state is preserved (Task 6b) - no reset needed
        # Note: started_by/started_at are preserved from original start
        await session.commit()

    # Cross-template bridge resume (SI-5 v2-4 §11.2)
    if exp.cross_template_enabled:
        try:
            await resume_experiment_with_bridges(db_cfg, exp.id)
        except Exception as e:
            logger.warning(f"Bridge resume for exp {exp.id} failed: {e}")


async def conclude_experiment(
    db_cfg, exp_id: int, winner_variant_id: int, actor: str | None = None
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        # Validate winner variant belongs to this experiment
        variant = await session.get(ExperimentVariant, winner_variant_id)
        if variant is None or variant.experiment_id != exp.id:
            raise ValueError(f"Winner variant {winner_variant_id} not found in experiment {exp.id}")
        exp.status = "concluded"
        exp.winner_variant_id = winner_variant_id
        exp.concluded_at = datetime.now(timezone.utc)
        if actor:
            exp.concluded_by = actor
        # Bandit state preserved for audit (Task 6b)

        # Placeholder: interpret result and store summary
        try:
            interpretation = await interpret_experiment_result(db_cfg, exp_id)
            exp.summary = interpretation
        except Exception as e:
            logger.warning(f"Failed to interpret experiment result for exp {exp_id}: {e}")

        await session.commit()

    # Cross-template winner propagation (SI-5 v2-4 §3.3, §5.2)
    if exp.cross_template_enabled:
        try:
            await conclude_experiment_with_bridges(db_cfg, exp.id, winner_variant_id)
        except Exception as e:
            logger.warning(f"Bridge conclusion for exp {exp.id} failed: {e}")


async def get_experiment(db_cfg, exp_id: int) -> Experiment | None:
    cfg = db_cfg
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        return await session.get(Experiment, exp_id)


async def list_experiments(db_cfg, status: str | None) -> list:
    cfg = db_cfg
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        stmt = select(Experiment)
        if status:
            stmt = stmt.where(Experiment.status == status)
        result = await session.execute(stmt)
        return list(result.scalars().all())
