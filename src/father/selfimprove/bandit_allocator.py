"""Bandit allocation algorithms (SI-5 v2)."""
from __future__ import annotations

import math
import os
import numpy as np
from typing import Any

from sqlalchemy import select
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import BanditState, BotRegistry

__all__ = [
    "thompson_sample_binary", "thompson_sample_gaussian",
    "update_thompson_binary", "update_thompson_gaussian",
    "ucb1_score", "ucb_tuned_score", "contextual_sample",
    "AUTO_THRESHOLD", "REVIEW_THRESHOLD",
]


def _auto_threshold() -> float:
    return float(os.environ.get("CROSS_BOT_AUTO_THRESHOLD", "0.7"))


def _review_threshold() -> float:
    return float(os.environ.get("CROSS_BOT_REVIEW_THRESHOLD", "0.4"))


AUTO_THRESHOLD = _auto_threshold()
REVIEW_THRESHOLD = _review_threshold()


async def _get_template_bot_count(template: str) -> int:
    from src.models.father import BotRegistry
    sm = get_sessionmaker(None)
    async with sm() as session:
        return len((await session.execute(
            select(BotRegistry).where(BotRegistry.template == template)
        )).scalars().all())


async def thompson_sample_binary(state: BanditState) -> float:
    """Draw sample from Beta(alpha, beta) posterior."""
    alpha = state.alpha or 1.0
    beta = state.beta or 1.0
    return float(np.random.beta(alpha, beta))


async def thompson_sample_gaussian(state: BanditState) -> float:
    """Draw sample from Gaussian posterior."""
    mu = state.mu or 0.0
    sigma2 = state.sigma2 or 1.0
    n_obs = state.n_obs or 0
    if n_obs == 0:
        return float(np.random.normal(0.0, 1.0))
    # Posterior variance = 1 / (1/prior_var + n/likelihood_var)
    # Assuming prior var = 1.0, likelihood var = 1.0
    posterior_var = 1.0 / (1.0 + state.n_obs)
    posterior_mean = state.mu  # simplified - proper update in update_thompson_gaussian
    return float(np.random.normal(posterior_mean, math.sqrt(posterior_var)))


async def update_thompson_binary(variant_id: int, reward: float) -> None:
    """Update Beta-Bernoulli posterior with binary reward."""
    pass  # Implemented in bandit_state persistence


async def update_thompson_gaussian(variant_id: int, reward: float) -> None:
    """Update Gaussian posterior with continuous reward."""
    pass  # Implemented in bandit_state persistence


async def ucb1_score(state: BanditState, total_pulls: int) -> float:
    """UCB1: mean + sqrt(2 * ln(total_pulls) / n_pulls)"""
    if state.ucb_n_pulls == 0:
        return float('inf')
    mean = state.ucb_sum_rewards / state.ucb_n_pulls
    return mean + math.sqrt(2 * math.log(total_pulls) / state.ucb_n_pulls)


async def ucb_tuned_score(state: BanditState, total_pulls: int) -> float:
    """UCB-Tuned: uses empirical variance for tighter bounds."""
    if state.ucb_n_pulls == 0:
        return float('inf')
    mean = state.ucb_sum_rewards / state.ucb_n_pulls
    # empirical variance for binary: p*(1-p)
    var = min(0.25, mean * (1 - mean) + math.sqrt(2 * math.log(total_pulls) / state.ucb_n_pulls))
    return mean + math.sqrt(var * math.log(total_pulls) / state.ucb_n_pulls)


async def _stability(template: str) -> float:
    """Template stability placeholder."""
    return 0.95
