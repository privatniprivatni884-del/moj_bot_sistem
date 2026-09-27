"""Model registry + fallback chain (SI-6 §3)."""
from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import select

import src.database as database
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.models.father import ModelRegistryRow

__all__ = [
    "DEFAULT_MODELS",
    "get_active_models",
    "upsert_model",
    "get_fallback_chain",
    "get_route_descriptor",
    "get_selectable_routes",
    "generate_route_key",
]

DEFAULT_MODELS = ["gpt-4o-mini", "claude-3-haiku", "gpt-3.5-turbo"]


def generate_route_key(provider: str, provider_model_id: str) -> str:
    """Deterministic route_key = sha256(provider:provider_model_id)[:16]."""
    return hashlib.sha256(f"{provider}:{provider_model_id}".encode()).hexdigest()[:16]


async def get_active_models(db_cfg) -> list[str]:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(ModelRegistryRow).where(ModelRegistryRow.is_active.is_(True))
            )
        ).scalars().all()
    if not rows:
        return list(DEFAULT_MODELS)
    return [r.model_name for r in rows] or list(DEFAULT_MODELS)


async def upsert_model(db_cfg, model_name: str, **attrs) -> None:
    """Insert or update a model registry entry.

    Writer rule (A17): registry service writes is_active only inside lifecycle transition.
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        row = (
            await session.execute(
                select(ModelRegistryRow).where(ModelRegistryRow.model_name == model_name)
            )
        ).scalar_one_or_none()
        if row is None:
            row = ModelRegistryRow(model_name=model_name, **attrs)
            session.add(row)
        else:
            for k, v in attrs.items():
                if hasattr(row, k) and v is not None:
                    setattr(row, k, v)
        await session.commit()


async def get_fallback_chain(db_cfg, template: str, intent: str) -> list[str]:
    configured = await get_optimizer_config(
        db_cfg, "fallback_chains", default={"default": list(DEFAULT_MODELS)}
    )
    if isinstance(configured, list):
        return configured
    key = f"{template}:{intent}"
    if key in configured:
        return configured[key]
    return configured.get("default", list(DEFAULT_MODELS))


async def get_route_descriptor(db_cfg, route_key: str) -> dict[str, Any] | None:
    """Get full route descriptor by route_key."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        row = (
            await session.execute(
                select(ModelRegistryRow).where(ModelRegistryRow.route_key == route_key)
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return {
            "model_name": row.model_name,
            "provider": row.provider,
            "provider_model_id": row.provider_model_id,
            "route_key": row.route_key,
            "catalog_id": row.catalog_id,
            "lifecycle_state": row.lifecycle_state,
            "source": row.source,
            "is_active": row.is_active,
            "cost_per_1k_input": row.cost_per_1k_input,
            "cost_per_1k_output": row.cost_per_1k_output,
            "max_tokens": row.max_tokens,
            "capabilities": row.capabilities,
            "latency_tier": row.latency_tier,
        }


async def get_selectable_routes(db_cfg) -> list[dict[str, Any]]:
    """Get all selectable routes (A16): is_active=true AND lifecycle_state IN ('active','canary')."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = await (
            await session.execute(
                select(ModelRegistryRow).where(
                    ModelRegistryRow.is_active.is_(True),
                    ModelRegistryRow.lifecycle_state.in_(["active", "canary"]),
                )
            )
        ).scalars().all()
    return [
        {
            "model_name": r.model_name,
            "provider": r.provider,
            "provider_model_id": r.provider_model_id,
            "route_key": r.route_key,
            "lifecycle_state": r.lifecycle_state,
            "is_canary": r.lifecycle_state == "canary",
        }
        for r in rows
    ]
