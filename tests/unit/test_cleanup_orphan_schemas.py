from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from scripts.cleanup_orphan_schemas import (
    RegistryUnavailableError,
    discover_orphan_schemas,
    get_registered_bot_ids,
    main,
)


async def _fake_registry(*args, **kwargs):
    return {"frizer_e276ed25", "zubar_00001111"}


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _FakeConn:
    def __init__(self, result):
        self._result = result

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, *args, **kwargs):
        return _FakeResult(self._result)


class _FakeEngine:
    def __init__(self, result):
        self._conn = _FakeConn(result)

    def connect(self):
        return self._conn

    async def dispose(self):
        pass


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


@pytest.mark.asyncio
async def test_unavailable_registry_raises():
    schemas = ["frizer_e276ed25"]
    with patch(
        "scripts.cleanup_orphan_schemas.list_schemas", new=AsyncMock(return_value=schemas)
    ), patch(
        "scripts.cleanup_orphan_schemas.get_registered_bot_ids", new=AsyncMock(return_value=None)
    ):
        with pytest.raises(RegistryUnavailableError):
            await discover_orphan_schemas("postgresql+asyncpg://x")


@pytest.mark.asyncio
async def test_main_aborts_when_registry_unavailable():
    with patch(
        "scripts.cleanup_orphan_schemas.discover_orphan_schemas",
        new=AsyncMock(side_effect=RegistryUnavailableError("nije dostupan")),
    ), patch(
        "scripts.cleanup_orphan_schemas.drop_schemas", new=AsyncMock()
    ) as drop_mock:
        code = await main(["--execute", "--db-url", "postgresql+asyncpg://x"])
    assert code == 2
    drop_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_registered_bot_ids_normalize_dash_to_underscore():
    fake_engine = _FakeEngine([("frizer-e276ed25",), ("zubar-00001111",)])
    with patch(
        "scripts.cleanup_orphan_schemas.create_async_engine",
        return_value=fake_engine,
    ):
        registered = await get_registered_bot_ids("postgresql+asyncpg://x")
    assert registered == {"frizer_e276ed25", "zubar_00001111"}
