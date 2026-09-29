"""Bandit reward mapping (SI-5 v2 §3.6/3.7)."""
from __future__ import annotations

import os
from typing import Any

from src.father.observability import metrics

__all__ = ["compute_reward"]


def _binary_weight() -> float:
    return float(os.environ.get("ABTEST_BANDIT_BINARY_WEIGHT", "0.5"))


def _cost_weight() -> float:
    return float(os.environ.get("ABTEST_BANDIT_COST_WEIGHT", "10.0"))


def _sat_weight() -> float:
    return float(os.environ.get("ABTEST_BANDIT_SAT_WEIGHT", "1.0"))


async def compute_reward(outcome: Any, cost: float, variant: Any) -> float:
    """
    Compute reward for a variant based on outcome and cost.

    Reward = binary_reward * BINARY_WEIGHT + cost_reward * COST_WEIGHT + sat_reward * SAT_WEIGHT

    Where:
    - binary_reward: 1.0 (improved), 0.5 (no_change), 0.0 (worsened)
    - cost_reward: -cost_usd (negative because cost is bad)
    - sat_reward: satisfaction/improvement score (0-1)
    """
    binary_weight = _binary_weight()
    cost_weight = _cost_weight()
    sat_weight = _sat_weight()

    reward_type = getattr(variant, "bandit_reward_type", "binary")

    # Binary reward from outcome status
    binary_reward = 0.5  # default no_change
    if hasattr(outcome, "outcome_status"):
        status_map = {"improved": 1.0, "no_change": 0.5, "worsened": 0.0}
        binary_reward = status_map.get(outcome.outcome_status, 0.5)

    # Cost component (negative because cost is bad)
    cost_reward = -cost

    # For continuous, use question_reduction_rate as continuous signal
    continuous_reward = 0.0
    if hasattr(outcome, "question_reduction_rate"):
        continuous_reward = outcome.question_reduction_rate or 0.0

    # Satisfaction score from outcome
    sat_reward = getattr(outcome, "satisfaction_score", None)
    if sat_reward is None:
        sat_reward = getattr(outcome, "satisfaction_score", 0.5)
    if sat_reward is None:
        # Derive from question_reduction_rate if available
        sat_reward = getattr(outcome, "question_reduction_rate", 0.5)

    # Compute total reward based on reward type
    if reward_type == "binary":
        total = binary_reward * binary_weight
    elif reward_type == "cost":
        total = cost_reward * cost_weight
    elif reward_type == "continuous":
        total = continuous_reward * binary_weight
    else:
        # Default: weighted combination
        total = (
            binary_reward * binary_weight +
            cost_reward * cost_weight +
            sat_reward * sat_weight
        )

    if metrics.metric_enabled():
        try:
            exp_id = str(getattr(variant, "experiment_id", "unknown"))
            var_id = str(getattr(variant, "id", "unknown"))
            metrics.bandit_reward.labels(experiment_id=exp_id, variant_id=var_id,
                                         reward_type=reward_type).observe(float(total))
        except Exception:  # noqa: BLE001
            pass

    return float(total)
