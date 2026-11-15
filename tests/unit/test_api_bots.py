"""Testovi za REST API registry deo (api_bots.py).

Fokus: fallback kada `father_registry.schema_name` nije postavljen, razlikovanje
"bot ne postoji" od "registry je nekonzistentan" i auth. SQL deo se izvrsava na
pravoj SQLite bazi (ATTACH), ne na mock-u — mock bi sakrio probleme sa semama.
"""

from __future__ import annotations

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from src.godfather.routes.api_bots import require_api_key
from src.godfather.routes.api_bots_registry import (
    BotNotFoundError,
    RegistryUnavailableError,
    _active_fathers,
    _find_bot_father,
    _resolve_schema,
)


class TestResolveSchema:
    def test_null_falls_back_to_father_schema(self):
        assert _resolve_schema(None) == "father"

    def test_empty_falls_back(self):
        assert _resolve_schema("") == "father"
        assert _resolve_schema("   ") == "father"

    def test_valid_schema_preserved(self):
        assert _resolve_schema("frizer_e276ed25") == "frizer_e276ed25"

    @pytest.mark.parametrize("bad", ['father"; DROP TABLE x; --', "father.bot_registry", "1abc", "a-b"])
    def test_unsafe_identifier_rejected(self, bad):
        assert _resolve_schema(bad) is None


async def _make_sessionmaker():
    """SQLite sa ATTACH-ovanim semama `godfather` i `father` (dijalekt-agnosticni test)."""
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.execute(text("ATTACH DATABASE ':memory:' AS godfather"))
        await conn.execute(text("ATTACH DATABASE ':memory:' AS father"))
        await conn.execute(text(
            "CREATE TABLE godfather.father_registry ("
            "id INTEGER PRIMARY KEY, father_id TEXT, schema_name TEXT, "
            "port INTEGER, status TEXT, is_active BOOLEAN)"
        ))
        await conn.execute(text(
            "CREATE TABLE father.bot_registry ("
            "bot_id TEXT PRIMARY KEY, owner_telegram_id INTEGER, template TEXT, "
            "status TEXT, is_active BOOLEAN, created_at TIMESTAMP, updated_at TIMESTAMP, "
            "father_id TEXT)"
        ))
        await conn.execute(text(
            "INSERT INTO godfather.father_registry "
            "(father_id, schema_name, port, status, is_active) "
            "VALUES ('f1', NULL, 8001, 'active', 1)"
        ))
        await conn.execute(text(
            "INSERT INTO father.bot_registry "
            "(bot_id, owner_telegram_id, template, status, is_active, father_id) "
            "VALUES ('bot1', 42, 'frizer', 'active', 1, 'f1')"
        ))
    return engine, async_sessionmaker(engine)


class TestRegistryLookup:
    async def test_null_schema_name_uses_fallback(self):
        engine, sm = await _make_sessionmaker()
        try:
            async with sm() as session:
                refs = await _active_fathers(session)
                assert [(r.father_id, r.schema, r.port) for r in refs] == [("f1", "father", 8001)]
        finally:
            await engine.dispose()

    async def test_find_bot_in_fallback_schema(self):
        engine, sm = await _make_sessionmaker()
        try:
            async with sm() as session:
                father = await _find_bot_father(session, "bot1")
                assert father.father_id == "f1"
                assert father.schema == "father"
        finally:
            await engine.dispose()

    async def test_unknown_bot_raises_bot_not_found(self):
        engine, sm = await _make_sessionmaker()
        try:
            async with sm() as session:
                with pytest.raises(BotNotFoundError):
                    await _find_bot_father(session, "nema-me")
        finally:
            await engine.dispose()

    async def test_unreadable_schema_raises_registry_unavailable(self):
        """Kada nijedna sema nije citljiva, to je 503, ne lazni 404."""
        engine, sm = await _make_sessionmaker()
        try:
            async with engine.begin() as conn:
                await conn.execute(text(
                    "UPDATE godfather.father_registry SET schema_name = 'missing_schema'"
                ))
            async with sm() as session:
                with pytest.raises(RegistryUnavailableError):
                    await _find_bot_father(session, "bot1")
        finally:
            await engine.dispose()


class TestApiKeyAuth:
    async def test_rejects_missing_key(self, monkeypatch):
        monkeypatch.setenv("BOT_MASTER_KEY", "secret-key")

        @require_api_key
        async def handler(request):
            return web.json_response({"ok": True})

        app = web.Application()
        app.router.add_get("/x", handler)
        client = TestClient(TestServer(app))
        await client.start_server()
        try:
            resp = await client.get("/x")
            assert resp.status == 401
        finally:
            await client.close()

    async def test_accepts_correct_key(self, monkeypatch):
        monkeypatch.setenv("BOT_MASTER_KEY", "secret-key")

        @require_api_key
        async def handler(request):
            return web.json_response({"ok": True})

        app = web.Application()
        app.router.add_get("/x", handler)
        client = TestClient(TestServer(app))
        await client.start_server()
        try:
            resp = await client.get("/x", headers={"X-API-Key": "secret-key"})
            assert resp.status == 200
        finally:
            await client.close()
