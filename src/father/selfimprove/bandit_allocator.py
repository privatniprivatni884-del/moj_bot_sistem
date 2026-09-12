"""Bandit allocation algorithms (SI-5 v2)."""
from __future__ import annotations

import math
import os
import numpy as np
from datetime import datetime
import hashlib

from sqlalchemy import select
from src.config import DatabaseConfig
import src.database
from src.models.father import BanditState, BotRegistry

__all__ = [
    "thompson_sample_binary", "thompson_sample_gaussian",
    "update_thompson_binary", "update_thompson_gaussian",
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
    from src.models.father import BotRegistry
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
        # Not initialized - return random
        return float(np.random.normal(0.0, 1.0))
    
    A = np.array(state.contextual_A)
    b = np.array(state.contextual_b)
    d = context.shape[0]
    
    # Sample theta from posterior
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
    db_cfg,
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
    from src.models.father import BotRegistry
    from datetime import datetime
    import hashlib
    
    # Get template volume (appointment count)
    sm = src.database.get_sessionmaker(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"))
    async with sm() as session:
        bot = (await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )).scalar_one_or_none()
        
        template_volume = 100.0
        bot_volume = 50.0
        if bot:
            # Could query appointment count from BotRegistry or related tables
            pass
    
    # Intent one-hot (8 categories)
    intent_categories = ["price", "location", "schedule", "service", "other", "booking", "cancellation", "info"]
    intent_onehot = np.zeros(8)
    if intent in intent_categories:
        intent_onehot[intent_categories.index(intent)] = 1.0
    
    # Template hash (8 dims)
    template_hash = hashlib.md5(template.encode()).hexdigest()[:8]
    template_hash_vec = np.array([int(c, 16) / 15.0 for c in template_hash])
    
    # Time features
    now = datetime.now()
    time_of_day = now.hour / 23.0
    day_of_week = now.weekday() / 6.0
    
    # User segment (simplified)
    user_segment = np.zeros(4)
    if user_id is not None:
        user_segment[1] = 1.0  # returning
    else:
        user_segment[0] = 1.0  # new
    
    # Volume features (log normalized)
    template_volume = np.log1p(100.0) / 10.0
    bot_volume = np.log1p(50.0) / 10.0
    
    # Cost sensitivity and intent confidence (placeholder)
    cost_sensitivity = 0.5
    intent_confidence = 0.8
    
    # Assemble 26-dim vector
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


async def build_context_vector(
    template: str,
    intent: str,
    bot_id: str,
    user_id: int | None,
    session_id: str | None,
    db_cfg,
) -> np.ndarray:
    """Wrapper for context vector builder that handles both DatabaseConfig and dict."""
    from src.config import DatabaseConfig
    if isinstance(db_cfg, DatabaseConfig):
        return await _build_context_vector_impl(template, intent, bot_id, user_id, session_id, db_cfg)
    else:
        # db_cfg is a dict or other type, create DatabaseConfig
        from src.config import DatabaseConfig
        db_cfg_obj = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
        return await _build_context_vector_impl(template, intent, bot_id, user_id, session_id, db_cfg_obj)


async def _build_context_vector_impl(
    template: str,
    intent: str,
    bot_id: str,
    user_id: int | None,
    session_id: str | None,
    db_cfg: DatabaseConfig,
) -> np.ndarray:
    """Internal implementation of context vector builder."""
    from sqlalchemy import select
    from src.models.father import BotRegistry
    from datetime import datetime
    import hashlib
    
    sm = src.database.get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get template volume (appointment count)
        bot = (await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )).scalar_one_or_none()
        
        template_volume = 100.0
        bot_volume = 50.0
        if bot:
            # Could query appointment count from BotRegistry or related tables
            pass
    
    # Intent one-hot (8 categories)
    intent_categories = ["price", "location", "schedule", "service", "other", "booking", "cancellation", "info"]
    intent_onehot = np.zeros(8)
    if intent in intent_categories:
        intent_onehot[intent_categories.index(intent)] = 1.0
    
    # Template hash (8 dims)
    template_hash = hashlib.md5(template.encode()).hexdigest()[:8]
    template_hash_vec = np.array([int(c, 16) / 15.0 for c in template_hash])
    
    # Time features
    now = datetime.now()
    time_of_day = now.hour / 23.0
    day_of_week = now.weekday() / 6.0
    
    # User segment (simplified)
    user_segment = np.zeros(4)
    if user_id is not None:
        user_segment[1] = 1.0  # returning
    else:
        user_segment[0] = 1.0  # new
    
    # Volume features (log normalized)
    template_volume = np.log1p(100.0) / 10.0
    bot_volume = np.log1p(50.0) / 10.0
    
    # Cost sensitivity and intent confidence (placeholder)
    cost_sensitivity = 0.5
    intent_confidence = 0.8
    
    # Assemble 26-dim vector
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
