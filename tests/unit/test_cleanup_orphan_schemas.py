from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from scripts.cleanup_orphan_schemas import discover_orphan_schemas


async def _fake_registry(*args, **kwargs):
    return {"frizer_e276ed25", "zubar_00001111"}


@pytest.mark.asyncio
async def test_discover_orphan_schemas():
    schemas = ["father", "godfather", "public", "pg_catalog", "config",
               "frizer_e276ed25", "zubar_00001111", "star_palac_abcd"]
    with patch(
        "scripts.cleanup_orphan_schemas.list_schemas", new=AsyncMock(return_value=schemas)
    ), patch(
        "scripts.cleanup_orphan_schemas.get_registered_bot_ids", new=AsyncMock(side_effect=_fake_registry)
    ):
        orphans = await discover_orphan_schemas("postgresql+asyncpg://x")
    assert "config" in orphans
    assert "star_palac_abcd" in orphans
    assert "frizer_e276ed25" not in orphans
    assert "zubar_00001111" not in orphans
    assert "father" not in orphans
    assert "godfather" not in orphans
    assert "public" not in orphans
    assert "pg_catalog" not in orphans


@pytest.mark.asyncio
async def test_empty_registry_marks_all_bots_orphan():
    schemas = ["frizer_e276ed25"]
    with patch(
        "scripts.cleanup_orphan_schemas.list_schemas", new=AsyncMock(return_value=schemas)
    ), patch(
        "scripts.cleanup_orphan_schemas.get_registered_bot_ids", new=AsyncMock(return_value=set())
    ):
        orphans = await discover_orphan_schemas("postgresql+asyncpg://x")
    assert "frizer_e276ed25" in orphans
