"""Optimizer config runtime loader (SI-6 §10)."""
from __future__ import annotations

import time
from typing import Any

from sqlalchemy import select

import src.database as database
from src.models.father import OptimizerConfig

__all__ = ["get_optimizer_config", "set_optimizer_config", "invalidate_config_cache"]

_CACHE: dict[tuple, tuple[float, Any]] = {}
_CACHE_TTL = 60.0


def invalidate_config_cache() -> None:
    _CACHE.clear()


def _cache_key(key, scope, scope_value):
    return (key, scope, scope_value)


async def get_optimizer_config(
    db_cfg,
    key: str,
    scope: str = "global",
    scope_value: str | None = None,
    default: Any = None,
) -> Any:
    ck = _cache_key(key, scope, scope_value)
    now = time.time()
    if ck in _CACHE and now - _CACHE[ck][0] < _CACHE_TTL:
        return _CACHE[ck][1]

    sm = database.get_sessionmaker(db_cfg)
    value = default
    async with sm() as session:
        for s, sv in ((scope, scope_value), ("global", None)):
            if sv is not None and s == scope:
                row = (
                    await session.execute(
                        select(OptimizerConfig).where(
                            OptimizerConfig.key == key,
                            OptimizerConfig.scope == s,
                            OptimizerConfig.scope_value == sv,
                        )
                    )
                ).scalar_one_or_none()
            elif sv is None:
                row = (
                    await session.execute(
                        select(OptimizerConfig).where(
                            OptimizerConfig.key == key,
                            OptimizerConfig.scope == s,
                            OptimizerConfig.scope_value.is_(None),
                        )
                    )
                ).scalar_one_or_none()
            else:
                continue
            if row is not None:
                value = row.value
                break

    _CACHE[ck] = (now, value)
    return value


async def set_optimizer_config(
    db_cfg, key: str, value: Any, scope: str = "global",
    scope_value: str | None = None, updated_by: str = "system",
) -> None:
    sm = database.get_sessionmaker(db_cfg)
    invalidate_config_cache()
    async with sm() as session:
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
            session.add(OptimizerConfig(
                key=key, value=value, scope=scope,
                scope_value=scope_value, updated_by=updated_by,
            ))
        else:
            row.value = value
            row.version = (row.version or 1) + 1
            row.updated_by = updated_by
        await session.commit()
