"""Multi-objective optimizer reward (SI-6 §2)."""
from __future__ import annotations

from typing import Any

__all__ = [
    "DEFAULT_WEIGHTS", "compute_optimizer_reward",
    "quality_score", "latency_score", "cost_score", "guardrail_violated",
]

DEFAULT_WEIGHTS = {"quality": 0.5, "latency": 0.2, "cost": 0.3}

_MAX_LATENCY_DEFAULT_MS = 5000.0
_MAX_COST_DEFAULT = 0.10
_GUARDRAIL_PENALTY = 10.0


def quality_score(outcome: Any, min_quality: float = 0.0) -> float:
    qrr = getattr(outcome, "question_reduction_rate", None)
    sat = getattr(outcome, "satisfaction_score", None)
    qrr = float(qrr) if qrr is not None else 0.5
    sat = float(sat) if sat is not None else qrr
    q = qrr * 0.6 + sat * 0.4
    floor = max(0.0, float(min_quality))
    return max(0.0, min(1.0, q - floor)) / max(1.0 - floor, 1e-9)


def latency_score(latency_ms: float, max_latency_ms: float = _MAX_LATENCY_DEFAULT_MS) -> float:
    return max(0.0, 1.0 - min(latency_ms, max_latency_ms) / max_latency_ms)


def cost_score(cost: float, max_cost: float = _MAX_COST_DEFAULT) -> float:
    return max(0.0, 1.0 - min(cost, max_cost) / max_cost)


def guardrail_violated(outcome: Any, cost: float, latency_ms: float, budgets: dict) -> bool:
    max_cost = float(budgets.get("max_cost", _MAX_COST_DEFAULT))
    max_lat = float(budgets.get("max_latency_p99_ms", _MAX_LATENCY_DEFAULT_MS))
    min_q = float(budgets.get("min_quality", 0.0))
    if cost > max_cost:
        return True
    if latency_ms > max_lat:
        return True
    qrr = getattr(outcome, "question_reduction_rate", None)
    if qrr is not None and float(qrr) < min_q:
        return True
    return False


def compute_optimizer_reward(
    db_cfg,
    outcome: Any,
    cost: float,
    latency_ms: float,
    weights: dict | None = None,
    budgets: dict | None = None,
) -> float:
    w = weights or DEFAULT_WEIGHTS
    budgets = budgets or {}
    if guardrail_violated(outcome, cost, latency_ms, budgets):
        return -_GUARDRAIL_PENALTY
    reward = (
        w.get("quality", 0.5) * quality_score(outcome)
        + w.get("latency", 0.2) * latency_score(latency_ms)
        + w.get("cost", 0.3) * cost_score(cost)
    )
    return max(0.0, min(1.0, reward))
