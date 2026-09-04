"""Optimizer assignment resolver (SI-6 §6/§1)."""
from __future__ import annotations

import os

from src.father.selfimprove.model_registry import get_fallback_chain
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.father.selfimprove.optimizer_reward import (  # noqa: F401
    compute_optimizer_reward,
    guardrail_violated,
)
from src.father.selfimprove.prompt_versioning import get_active_prompt_version_info

__all__ = [
    "optimizer_enabled", "resolve_optimizer_config", "select_optimizer_variant",
    "hard_budgets_violated", "build_optimizer_context",
]


def optimizer_enabled() -> bool:
    return os.environ.get("OPTIMIZER_ENABLED", "false").lower() == "true"


async def resolve_optimizer_config(db_cfg, template: str, intent: str) -> dict:
    weights = await get_optimizer_config(
        db_cfg, "reward_weights", default={"quality": 0.5, "latency": 0.2, "cost": 0.3}
    )
    budgets = await get_optimizer_config(
        db_cfg, "hard_budgets", default={"max_cost": 0.10, "max_latency_p99_ms": 5000, "min_quality": 0.2}
    )
    chain = await get_fallback_chain(db_cfg, template, intent)
    prompt_version = await get_active_prompt_version_info(db_cfg, template, intent)
    return {
        "weights": weights, "budgets": budgets, "fallback_chain": chain,
        "prompt_version": prompt_version,
    }


async def hard_budgets_violated(db_cfg, outcome, cost: float, latency_ms: float, template: str, intent: str) -> bool:
    cfg = await resolve_optimizer_config(db_cfg, template, intent)
    return guardrail_violated(outcome, cost, latency_ms, cfg["budgets"])


async def select_optimizer_variant(db_cfg, exp, template: str, intent: str) -> dict | None:
    """Return the resolved (prompt_version, model, heuristic) tuple for a request."""
    from src.father.selfimprove.bandit_assignment import get_variant_for_request  # noqa: F401
    # Reuse bandit selection first; if it returns a variant we augment.
    # In shadow mode we simply resolve config and return metadata.
    cfg = await resolve_optimizer_config(db_cfg, template, intent)
    model = cfg["fallback_chain"][0] if cfg["fallback_chain"] else None
    pv = cfg["prompt_version"]
    return {
        "prompt_version_id": pv["version_id"] if pv else None,
        "prompt_text": pv["prompt_text"] if pv else None,
        "model": model,
        "heuristic_params": {"confidence_cutoff": 0.7},
        "weights": cfg["weights"],
        "budgets": cfg["budgets"],
    }


def build_optimizer_context(config: dict) -> dict:
    return {
        "model": config.get("model"),
        "prompt_version_id": config.get("prompt_version_id"),
        "heuristic_params": config.get("heuristic_params"),
    }
