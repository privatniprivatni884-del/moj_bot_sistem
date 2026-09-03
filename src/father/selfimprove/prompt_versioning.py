"""Immutable prompt versioning (SI-6/SI-7 §4)."""
from __future__ import annotations

import hashlib

from sqlalchemy import select

import src.database as database
from src.models.father import PromptVersion

__all__ = [
    "hash_prompt", "create_prompt_version", "get_active_prompt_version",
    "create_prompt_version_info", "get_active_prompt_version_info",
]


def hash_prompt(prompt_text: str) -> str:
    return hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()


def create_prompt_version_info(
    prompt_text: str,
    parent_version_id: int | None = None,
    created_by: str = "system",
    change_proposal_id: int | None = None,
) -> dict:
    return {
        "prompt_text": prompt_text,
        "prompt_hash": hash_prompt(prompt_text),
        "parent_version_id": parent_version_id,
        "created_by": created_by,
        "change_proposal_id": change_proposal_id,
    }


async def create_prompt_version(
    db_cfg, template: str, intent: str, prompt_text: str,
    parent_version_id: int | None = None,
    created_by: str = "system",
    change_proposal_id: int | None = None,
) -> PromptVersion:
    info = create_prompt_version_info(prompt_text, parent_version_id, created_by, change_proposal_id)
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        # deactivate previous active version for (template, intent)
        prev = (
            await session.execute(
                select(PromptVersion).where(
                    PromptVersion.template == template,
                    PromptVersion.intent == intent,
                    PromptVersion.is_active.is_(True),
                )
            )
        ).scalars().all()
        for p in prev:
            p.is_active = False
        obj = PromptVersion(template=template, intent=intent, **info)
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj


async def get_active_prompt_version(db_cfg, template: str, intent: str) -> PromptVersion | None:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        return (
            await session.execute(
                select(PromptVersion).where(
                    PromptVersion.template == template,
                    PromptVersion.intent == intent,
                    PromptVersion.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()


async def get_active_prompt_version_info(db_cfg, template: str, intent: str) -> dict | None:
    pv = await get_active_prompt_version(db_cfg, template, intent)
    return None if pv is None else {
        "version_id": pv.id, "prompt_text": pv.prompt_text,
        "prompt_hash": pv.prompt_hash, "parent_version_id": pv.parent_version_id,
        "created_by": pv.created_by,
    }
