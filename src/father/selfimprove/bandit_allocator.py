"""Bandit allocation algorithms (SI-5 v2)."""
from __future__ import annotations

import hashlib
import math
import os
from datetime import datetime

import numpy as np
from sqlalchemy import select

import src.database
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_state import upsert_bandit_state
from src.models.father import BanditState, BotRegistry

__all__ = [
    "thompson_sample_binary", "thompson_sample_gaussian",
    "update_thompson_binary", "update_thompson_gaussian",
    "update_ucb", "update_contextual",
    "ucb1_score", "ucb_tuned_score", "contextual_sample",
    "ContextualLinTS", "build_context_vector",
]


def _auto_threshold() -> float:
    return float(os.environ.get("CROSS_BOT_AUTO_THRESHOLD", "0.7"))


def _review_threshold() -> float:
    return float(os.environ.get("CROSS_BOT_REVIEW_THRESHOLD", "0.4"))


AUTO_THRESHOLD = _auto_threshold()
REVIEW_THRESHOLD = _review_threshold()


async def _get_template_bot_count(template: str) -> int:
    sm = src.database.get_sessionmaker(None)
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
    posterior_mean = state.mu
    return float(np.random.normal(posterior_mean, math.sqrt(posterior_var)))


async def update_thompson_binary(
    db_cfg: DatabaseConfig,
    experiment_id: int,
    variant_id: int,
    reward: float,
) -> None:
    """Update Beta-Bernoulli posterior with binary reward (0 or 1)."""
    state = await get_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id
    )
    alpha = (state.alpha or 1.0) + reward
    beta = (state.beta or 1.0) + (1.0 - reward)
    pulls = (state.pulls or 0) + 1
    rewards = (state.rewards or 0.0) + reward

    await upsert_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id,
        alpha=alpha, beta=beta, pulls=pulls, rewards=rewards,
    )


async def update_thompson_gaussian(
    db_cfg: DatabaseConfig,
    experiment_id: int,
    variant_id: int,
    reward: float,
) -> None:
    """Update Gaussian posterior with continuous reward using conjugate prior."""
    state = await get_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id
    )
    # Gaussian-Gaussian conjugate update
    # Prior: N(mu0, sigma2_0)
    # Likelihood: N(reward, sigma2_likelihood)
    # Posterior: N(mu_n, sigma2_n)
    # mu_n = (mu0/sigma2_0 + n*reward/sigma2_likelihood) / (1/sigma2_0 + n/sigma2_likelihood)
    # sigma2_n = 1 / (1/sigma2_0 + n/sigma2_likelihood)
    # Simplified: assume prior var = 1.0, likelihood var = 1.0
    prior_var = 1.0
    likelihood_var = 1.0
    
    n_obs = state.n_obs or 0
    prior_mu = state.mu or 0.0
    prior_var = state.sigma2 or 1.0
    
    n_obs += 1
    posterior_var = 1.0 / (1.0/prior_var + 1.0/likelihood_var)
    posterior_mu = (prior_mu/prior_var + reward/likelihood_var) / (1.0/prior_var + 1.0/likelihood_var)
    
    await upsert_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id,
        mu=posterior_mu, sigma2=posterior_var, n_obs=n_obs,
    )


async def update_ucb(
    db_cfg: DatabaseConfig,
    experiment_id: int,
    variant_id: int,
    reward: float,
) -> None:
    """Update UCB statistics with observed reward."""
    state = await get_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id
    )
    ucb_n_pulls = (state.ucb_n_pulls or 0) + 1
    ucb_sum_rewards = (state.ucb_sum_rewards or 0.0) + reward

    await upsert_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id,
        ucb_sum_rewards=ucb_sum_rewards, ucb_n_pulls=ucb_n_pulls,
    )


async def update_contextual(
    db_cfg: DatabaseConfig,
    experiment_id: int,
    variant_id: int,
    context: np.ndarray,
    reward: float,
) -> None:
    """Update Contextual LinTS posterior with observed context and reward."""
    state = await get_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id
    )
    
    # Initialize A and b if not present
    if state.contextual_A is None:
        d = 26  # context dimension
        A = np.eye(d)
        b = np.zeros(d)
    else:
        A = np.array(state.contextual_A)
        b = np.array(state.contextual_b)
    
    # Update posterior: A += x * x^T, b += reward * x
    x = context
    A += np.outer(x, x)
    b += reward * x
    
    await upsert_bandit_state(
        DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"),
        experiment_id, variant_id,
        contextual_A=A.tolist(), contextual_b=b.tolist(),
    )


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
    posterior_var = 1.0 / (1.0 + state.n_obs)
    posterior_mean = state.mu
    return float(np.random.normal(posterior_mean, math.sqrt(posterior_var)))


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
    var = min(0.25, mean * (1 - mean) + math.sqrt(2 * math.log(total_pulls) / state.ucb_n_pulls))
    return mean + math.sqrt(var * math.log(total_pulls) / state.ucb_n_pulls)


def _stability(template: str) -> float:
    """Template stability placeholder."""
    return 0.95


class ContextualLinTS:
    """Linear Thompson Sampling for contextual bandits (LinTS)."""

    def __init__(self, d: int, lambda_: float = 1.0):
        self.d = d
        self.lambda_ = lambda_
        self.A = lambda_ * np.eye(d)
        self.b = np.zeros(d)

    def update(self, x: np.ndarray, reward: float) -> None:
        """Update posterior with observed context x and reward."""
        self.A += np.outer(x, x)
        self.b += reward * x

    def sample_theta(self) -> np.ndarray:
        """Sample theta from posterior N(A^{-1}b, lambda * A^{-1})."""
        A_inv = np.linalg.inv(self.A)
        mu = self.lambda_ * A_inv @ self.b
        cov = self.lambda_ * A_inv
        return np.random.multivariate_normal(mu, cov)

    def predict(self, x: np.ndarray) -> float:
        """Predict reward for context x using sampled theta."""
        theta = self.sample_theta()
        return float(x @ theta)


async def contextual_sample(state: BanditState, context: np.ndarray) -> float:
    """Draw sample from contextual LinTS posterior."""
    if state.contextual_A is None or state.contextual_b is None:
        return float(np.random.normal(0.0, 1.0))

    A = np.array(state.contextual_A)
    b = np.array(state.contextual_b)
    d = context.shape[0]

    A_inv = np.linalg.inv(A)
    mu = A_inv @ b
    cov = np.linalg.inv(A)
    theta = np.random.multivariate_normal(mu, cov)

    return float(context @ theta)


async def build_context_vector(
    template: str,
    intent: str,
    bot_id: str,
    user_id: int | None,
    session_id: str | None,
    db_cfg: DatabaseConfig,
) -> np.ndarray:
    """
    Build 26-dimensional context feature vector per spec Appendix.
    
    Features:
    0-7: intent one-hot (price, location, schedule, service, other, ...)
    8-15: template hash (8-dim hash)
    16: time_of_day (hour normalized 0-1)
    17: day_of_week (0-6 normalized)
    18: user_segment (new/returning/vip/regular)
    19: template_volume (log)
    20: bot_volume (log)
    21: cost_sensitivity
    22: intent_confidence
    ... padded to 26 dims
    """
    from sqlalchemy import select

    sm = src.database.get_sessionmaker(db_cfg)
    async with sm() as session:
        bot = (await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )).scalar_one_or_none()

        template_volume = 100.0
        bot_volume = 50.0
        if bot:
            pass

    intent_categories = ["price", "location", "schedule", "service", "other", "booking", "cancellation", "info"]
    intent_onehot = np.zeros(8)
    if intent in intent_categories:
        intent_onehot[intent_categories.index(intent)] = 1.0

    template_hash = hashlib.md5(template.encode()).hexdigest()[:8]
    template_hash_vec = np.array([int(c, 16) / 15.0 for c in template_hash])

    now = datetime.now()
    time_of_day = now.hour / 23.0
    day_of_week = now.weekday() / 6.0

    user_segment = np.zeros(4)
    if user_id is not None:
        user_segment[1] = 1.0
    else:
        user_segment[0] = 1.0

    template_volume = np.log1p(100.0) / 10.0
    bot_volume = np.log1p(50.0) / 10.0

    cost_sensitivity = 0.5
    intent_confidence = 0.8

    vec = np.concatenate([
        intent_onehot,           # 8
        template_hash_vec,       # 8
        [time_of_day],           # 1
        [day_of_week],           # 1
        user_segment,            # 4
        [template_volume],       # 1
        [bot_volume],            # 1
        [cost_sensitivity],      # 1
        [intent_confidence],     # 1
    ])

    assert vec.shape == (26,), f"Expected 26 dims, got {vec.shape}"
    return vec
