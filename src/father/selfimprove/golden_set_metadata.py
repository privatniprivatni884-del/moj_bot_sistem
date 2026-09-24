"""Golden Set Metadata service layer (v1-17)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

import src.database as database
from src.models.father import GoldenSetMetadata

__all__ = [
    "create_golden_set_version",
    "get_golden_set_metadata",
    "list_golden_set_metadata",
    "get_golden_set_versions",
    "update_golden_set_metadata",
    "deprecate_golden_set_version",
    "resolve_golden_set_version_id",
]


async def create_golden_set_version(
    db_cfg: Any,
    name: str,
    version: str,
    description: str | None = None,
    tags: dict | None = None,
    author: str = "system",
) -> GoldenSetMetadata:
    """Create a new golden set version."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        obj = GoldenSetMetadata(
            name=name,
            version=version,
            description=description,
            tags=tags,
            author=author,
            is_active=True,
        )
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj


async def get_golden_set_metadata(
    db_cfg: Any,
    name: str,
    version: str,
) -> GoldenSetMetadata | None:
    """Get a specific golden set version by name and version."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        return (
            await session.execute(
                select(GoldenSetMetadata).where(
                    GoldenSetMetadata.name == name,
                    GoldenSetMetadata.version == version,
                )
            )
        ).scalar_one_or_none()


async def list_golden_set_metadata(
    db_cfg: Any,
    name: str | None = None,
    active_only: bool = True,
) -> list[GoldenSetMetadata]:
    """List golden set metadata entries."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        stmt = select(GoldenSetMetadata).order_by(GoldenSetMetadata.name, GoldenSetMetadata.version)
        if name:
            stmt = stmt.where(GoldenSetMetadata.name == name)
        if active_only:
            stmt = stmt.where(GoldenSetMetadata.is_active.is_(True))
        return (await session.execute(stmt)).scalars().all()


async def get_golden_set_versions(
    db_cfg: Any,
    name: str,
) -> list[GoldenSetMetadata]:
    """Get all versions for a golden set name, ordered by version desc."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        return (
            await session.execute(
                select(GoldenSetMetadata)
                .where(GoldenSetMetadata.name == name)
                .order_by(GoldenSetMetadata.version.desc())
            )
        ).scalars().all()


async def update_golden_set_metadata(
    db_cfg: Any,
    name: str,
    version: str,
    description: str | None = None,
    tags: dict | None = None,
    is_active: bool | None = None,
) -> GoldenSetMetadata | None:
    """Update golden set metadata (description, tags, is_active)."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        obj = (
            await session.execute(
                select(GoldenSetMetadata).where(
                    GoldenSetMetadata.name == name,
                    GoldenSetMetadata.version == version,
                )
            )
        ).scalar_one_or_none()
        if obj is None:
            return None
        if description is not None:
            obj.description = description
        if tags is not None:
            obj.tags = tags
        if is_active is not None:
            obj.is_active = is_active
            if not is_active and obj.deprecated_at is None:
                obj.deprecated_at = datetime.now(timezone.utc)
        obj.updated_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(obj)
        return obj


async def deprecate_golden_set_version(
    db_cfg: Any,
    name: str,
    version: str,
) -> GoldenSetMetadata | None:
    """Deprecate a golden set version (set is_active=false, deprecated_at=now)."""
    return await update_golden_set_metadata(db_cfg, name, version, is_active=False)


async def resolve_golden_set_version_id(
    db_cfg: Any,
    name: str,
    version_id: int | None = None,
) -> int:
    """Resolve golden_set_version_id from explicit ID or latest active version for name.

    Args:
        db_cfg: Database configuration
        name: Golden set name (e.g., "booking_v1")
        version_id: Optional explicit version ID

    Returns:
        Resolved version_id

    Raises:
        ValueError: If version_id doesn't exist or isn't active, or no active version for name
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        if version_id is not None:
            # Explicit version_id provided - validate it exists and is active
            obj = await session.get(GoldenSetMetadata, version_id)
            if obj is None:
                raise ValueError(f"Golden set version {version_id} not found")
            if not obj.is_active:
                raise ValueError(f"Golden set version {version_id} is deprecated")
            if obj.name != name:
                raise ValueError(f"Version {version_id} belongs to '{obj.name}', not '{name}'")
            return version_id

        # No version_id provided - fetch latest active version for name
        obj = (
            await session.execute(
                select(GoldenSetMetadata)
                .where(
                    GoldenSetMetadata.name == name,
                    GoldenSetMetadata.is_active.is_(True),
                )
                .order_by(GoldenSetMetadata.version.desc())
            )
        ).scalar_one_or_none()

        if obj is None:
            raise ValueError(f"No active golden set version found for '{name}'")
        return obj.id
