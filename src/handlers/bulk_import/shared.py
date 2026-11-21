"""Shared utilities for bulk_import to break circular imports."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import async_sessionmaker

if TYPE_CHECKING:
    pass

from src.config import load_config


def _get_owner_id(context) -> int:
    """Get owner ID from bot config."""
    return load_config(context.bot_data.get("_bot_id", "config")).bot.owner_id


async def _get_owner_db_id(sm: async_sessionmaker, owner_tg_id: int) -> int | None:
    """Get owner database ID from telegram ID."""
    from sqlalchemy import select

    from src.models.child import Owner

    async with sm() as session:
        result = await session.execute(
            select(Owner).where(Owner.telegram_id == owner_tg_id)
        )
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


def _format_errors(errors: list[dict]) -> str:
    """Format import errors for display."""
    return "\n".join(f"{e['row']}: {e['error']}" for e in errors[:10])

