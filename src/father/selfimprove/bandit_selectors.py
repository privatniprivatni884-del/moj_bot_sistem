"""Bandit variant selection algorithms (SI-5 v2)."""

from __future__ import annotations

from typing import Optional

import numpy as np

import src.database
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_allocator import (
    build_context_vector,
    contextual_sample,
    thompson_sample_binary,
    thompson_sample_gaussian,
    ucb1_score,
    ucb_tuned_score,
)
from src.father.selfimprove.bandit_state import get_bandit_state
from src.models.father import BanditState, ExperimentVariant


async def _get_total_pulls(db_cfg: DatabaseConfig, experiment_id: int) -> int:
    """Get total pulls across all variants in an experiment."""
    from sqlalchemy import func, select

    sm = src.database.get_sessionmaker(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    )
    async with sm() as session:
        total = await session.execute(
            select(func.coalesce(func.sum(BanditState.ucb_n_pulls), 0)).where(
                BanditState.experiment_id == experiment_id
            )
        )
        return int(total.scalar() or 0)


async def thompson_binary_select(
    experiment_id: int,
    variants: list,
    bandit_config: dict,
    db_cfg: DatabaseConfig,
) -> Optional["ExperimentVariant"]:
    """Thompson Sampling for binary rewards (Beta-Bernoulli)."""
    cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    samples = []
    variants_list = []

    for v in variants:
        state = await get_bandit_state(cfg, experiment_id, v.id)
        if state is None:
            sample = float(np.random.beta(1.0, 1.0))
        else:
            sample = await thompson_sample_binary(state)
        samples.append(sample)
        variants_list.append(v)

    if not variants_list:
        return None

    idx = int(np.argmax(samples))
    return variants_list[idx]


async def thompson_gaussian_select(
    experiment_id: int,
    variants: list,
    db_cfg: DatabaseConfig,
) -> Optional["ExperimentVariant"]:
    """Thompson Sampling for Gaussian rewards (continuous)."""
    cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    samples = []
    variants_list = []

    for v in variants:
        state = await get_bandit_state(cfg, experiment_id, v.id)
        if state is None:
            sample = float(np.random.normal(0.0, 1.0))
        else:
            sample = await thompson_sample_gaussian(state)
        samples.append(sample)
        variants_list.append(v)

    if not variants_list:
        return None

    idx = int(np.argmax(samples))
    return variants_list[idx]


async def ucb1_select(
    experiment_id: int,
    variants: list,
    db_cfg: DatabaseConfig,
) -> Optional["ExperimentVariant"]:
    """UCB1 selection."""
    cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    total_pulls = await _get_total_pulls(cfg, experiment_id)
    if total_pulls == 0:
        total_pulls = 1

    scores = []
    variants_list = []

    for v in variants:
        state = await get_bandit_state(cfg, experiment_id, v.id)
        if state is None:
            score = float("inf")
        else:
            score = await ucb1_score(state, total_pulls)
        scores.append(score)
        variants_list.append(v)

    if not variants_list:
        return None

    idx = int(np.argmax(scores))
    return variants_list[idx]


async def ucb_tuned_select(
    experiment_id: int,
    variants: list,
    db_cfg: DatabaseConfig,
) -> Optional["ExperimentVariant"]:
    """UCB-Tuned selection."""
    cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    total_pulls = await _get_total_pulls(cfg, experiment_id)
    if total_pulls == 0:
        total_pulls = 1

    scores = []
    variants_list = []

    for v in variants:
        state = await get_bandit_state(cfg, experiment_id, v.id)
        if state is None:
            score = float("inf")
        else:
            score = await ucb_tuned_score(state, total_pulls)
        scores.append(score)
        variants_list.append(v)

    if not variants_list:
        return None

    idx = int(np.argmax(scores))
    return variants_list[idx]


async def contextual_select(
    experiment_id: int,
    variants: list,
    bot_id: str,
    user_id: str,
    session_id: str,
    template: str,
    intent: str,
    db_cfg: DatabaseConfig,
) -> Optional["ExperimentVariant"]:
    """Contextual LinTS selection."""
    cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    ctx = await build_context_vector(template, "price", bot_id, None, None, cfg)

    scores = []
    variants_list = []

    for v in variants:
        state = await get_bandit_state(cfg, experiment_id, v.id)
        if state is None or state.contextual_A is None or state.contextual_b is None:
            score = float(np.random.normal(0.0, 1.0))
        else:
            score = await contextual_sample(state, ctx)
        scores.append(score)
        variants_list.append(v)

    if not variants_list:
        return None

    idx = int(np.argmax(scores))
    return variants_list[idx]
