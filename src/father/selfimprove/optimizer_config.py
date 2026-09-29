"""Optimizer config runtime loader (SI-6 §10)."""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select

import src.database as database
from src.models.father import OptimizerConfig

__all__ = [
    "get_optimizer_config",
    "set_optimizer_config",
    "invalidate_config_cache",
    "DEFAULT_EVAL_CONFIG",
    "DEFAULT_AUTO_ROLLBACK_CONFIG",
    "DEFAULT_MODEL_DISCOVERY_CONFIG",
]

_CACHE: dict[tuple, tuple[float, Any]] = {}
_CACHE_TTL = 60.0

# Default configuration values for SI-6/7-v1 keys
DEFAULT_EVAL_CONFIG = {
    "min_quality": 0.7,
    "max_latency_p99_ms": 5000,
    "judge_model": "openai/gpt-oss-120b",
    # Golden Set Fallback Chain (SI-6/7-v1.1)
    "golden_set_fallback_chain": [
        "template_{template}",
        "intent_{intent}",
        "global_default",
    ],
    "golden_set_require_exact_match": False,
}

DEFAULT_AUTO_ROLLBACK_CONFIG = {
    "enabled": True,
    "min_pulls": 20,
    "sigma_multiplier": 2.0,
    "check_interval_hours": 1,
}

DEFAULT_COST_BUDGET_CONFIG = {
    "global_daily_usd": 50.0,
    "variant_daily_usd": 5.0,
    "warning_threshold": 0.8,
}

# Model Discovery defaults (SI-6/7-v1-4 Phase 2)
DEFAULT_MODEL_DISCOVERY_CONFIG = {
    "enabled": False,
    "sync_schedule": "0 3 * * 1",  # Weekly Monday 03:00 UTC
    "price_limit_per_1k": 0.50,
    "canary_traffic_pct": 5,
    "min_canary_calls": 100,
    "max_canary_hours": 24,
    "eval_threshold": 70,
    "judge_model_route": "groq",
    "dry_run_default": True,
}

# Combined defaults for easy lookup
_DEFAULT_CONFIG = {
    **{f"eval.{k}": v for k, v in DEFAULT_EVAL_CONFIG.items()},
    **{f"auto_rollback.{k}": v for k, v in DEFAULT_AUTO_ROLLBACK_CONFIG.items()},
    **{f"cost_budget.{k}": v for k, v in DEFAULT_COST_BUDGET_CONFIG.items()},
    **{f"model_discovery.{k}": v for k, v in DEFAULT_MODEL_DISCOVERY_CONFIG.items()},
}


def invalidate_config_cache() -> None:
    _CACHE.clear()


def _cache_key(key: str, scope: str, scope_value: str | None) -> tuple:
    return (key, scope, scope_value)


def _get_default(key: str) -> Any | None:
    """Get built-in default value for known SI-6/7-v1 config keys."""
    return _DEFAULT_CONFIG.get(key)


async def get_optimizer_config(
    db_cfg,
    key: str,
    scope: str = "global",
    scope_value: str | None = None,
    default: Any | None = None,
) -> Any | None:
    """
    Get optimizer config value with fallback chain:
    1. scope-specific (e.g., template-specific)
    2. global
    3. built-in default (SI-6/7-v1 known keys)
    4. caller-provided default
    """
    ck = (key, scope, scope_value)
    now = time.time()
    if ck in _CACHE and now - _CACHE[ck][0] < _CACHE_TTL:
        return _CACHE[ck][1]

    value = None
    found = False

    async with database.get_sessionmaker(db_cfg)() as session:
        # 1. scope-specific (if provided)
        if scope_value is not None and scope != "global":
            row = (
                await session.execute(
                    select(OptimizerConfig).where(
                        OptimizerConfig.key == key,
                        OptimizerConfig.scope == scope,
                        OptimizerConfig.scope_value == scope_value,
                    )
                )
            ).scalar_one_or_none()
            if row is not None:
                value = row.value
                found = True

        # 2. global (if not found)
        if not found:
            row = (
                await session.execute(
                    select(OptimizerConfig).where(
                        OptimizerConfig.key == key,
                        OptimizerConfig.scope == "global",
                        OptimizerConfig.scope_value.is_(None),
                    )
                )
            ).scalar_one_or_none()
            if row is not None:
                value = row.value
                found = True

    # 3. built-in default (SI-6/7-v1 known keys)
    if not found:
        value = _get_default(key)
        found = value is not None

    # 4. caller-provided default
    if not found:
        value = default

    _CACHE[(key, scope, scope_value)] = (time.time(), value)
    return value


async def set_optimizer_config(
    db_cfg,
    key: str,
    value: Any,
    scope: str = "global",
    scope_value: str | None = None,
    updated_by: str = "system",
) -> None:
    invalidate_config_cache()
    async with database.get_sessionmaker(db_cfg)() as session:
        row = (
            await session.execute(
                select(OptimizerConfig).where(
                    OptimizerConfig.key == key,
                    OptimizerConfig.scope == scope,
                    OptimizerConfig.scope_value == scope_value,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            session.add(
                OptimizerConfig(
                    key=key,
                    value=value,
                    scope=scope,
                    scope_value=scope_value,
                    updated_by=updated_by,
                )
            )
        else:
            row.value = value
            row.version = (row.version or 1) + 1
            row.updated_by = updated_by
        await session.commit()
