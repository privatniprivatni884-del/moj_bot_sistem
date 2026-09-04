"""Model registry + fallback chain (SI-6 §3)."""
from __future__ import annotations

from sqlalchemy import select

import src.database as database
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.models.father import ModelRegistryRow

__all__ = [
    "DEFAULT_MODELS", "get_active_models", "upsert_model",
    "get_fallback_chain",
]

DEFAULT_MODELS = ["gpt-4o-mini", "claude-3-haiku", "gpt-3.5-turbo"]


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
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        row = (
            await session.execute(
                select(ModelRegistryRow).where(ModelRegistryRow.model_name == model_name)
            )
        ).scalar_one_or_none()
        if row is None:
            session.add(ModelRegistryRow(model_name=model_name, **attrs))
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
