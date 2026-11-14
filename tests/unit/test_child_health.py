"""Tests for child bot health endpoint."""

from __future__ import annotations

import json
from unittest.mock import MagicMock


class TestChildHealthEndpoint:
    """Tests for the child bot /health endpoint."""

    async def test_health_returns_200_when_healthy(self):
        from src.bot.child.health import create_health_app, health_handler

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=MagicMock(),
            degraded_features=[],
            father_available=True,
        )

        request = MagicMock()
        request.method = "GET"
        request.app = app

        # Call the handler directly
        resp = await health_handler(request)

        # Check response
        assert resp.status == 200
        data = json.loads(resp.body)
        assert data["status"] == "ok"
        assert data["bot_id"] == "test-bot"
        assert data["db"] is True
        assert data["father"] is True
        assert data["degraded_features"] == []

    async def test_health_returns_503_when_db_down(self):
        from src.bot.child.health import create_health_app, health_handler

        # Create app with failing sessionmaker
        failing_sm = MagicMock()
        failing_sm.side_effect = Exception("DB connection failed")

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=failing_sm,
            degraded_features=[],
            father_available=True,
        )

        request = MagicMock()
        request.method = "GET"
        request.app = app

        resp = await health_handler(request)

        assert resp.status == 503
        data = json.loads(resp.body)
        assert data["status"] == "degraded"
        assert data["db"] is False

    async def test_health_shows_degraded_features(self):
        from src.bot.child.health import create_health_app, health_handler

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=MagicMock(),
            degraded_features=["reminders", "daily_reports"],
            father_available=True,
        )

        request = MagicMock()
        request.method = "GET"
        request.app = app

        resp = await health_handler(request)

        assert resp.status == 200  # Still 200 if only degraded features
        data = json.loads(resp.body)
        assert "reminders" in data["degraded_features"]
        assert "daily_reports" in data["degraded_features"]

    async def test_health_father_unavailable(self):
        from src.bot.child.health import create_health_app, health_handler

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=MagicMock(),
            degraded_features=[],
            father_available=False,
        )

        request = MagicMock()
        request.method = "GET"
        request.app = app

        resp = await health_handler(request)

        assert resp.status == 200
        data = json.loads(resp.body)
        assert data["father"] is False

    async def test_health_includes_uptime(self):
        from src.bot.child.health import create_health_app, health_handler

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=MagicMock(),
            degraded_features=[],
            father_available=True,
        )

        request = MagicMock()
        request.method = "GET"
        request.app = app

        resp = await health_handler(request)

        assert resp.status == 200
        data = json.loads(resp.body)
        assert "uptime_s" in data
        assert isinstance(data["uptime_s"], (int, float))
        assert data["uptime_s"] >= 0

    async def test_health_includes_version(self):
        from src.bot.child.health import create_health_app, health_handler

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=MagicMock(),
            degraded_features=[],
            father_available=True,
        )

        request = MagicMock()
        request.method = "GET"
        request.app = app

        resp = await health_handler(request)

        assert resp.status == 200
        data = json.loads(resp.body)
        assert "version" in data
        assert isinstance(data["version"], str)


class TestChildHealthServer:
    """Integration tests for the health server."""

    async def test_health_server_starts_on_port(self):
        from src.bot.child.health import start_health_server

        # Just test it can be created without errors
        runner = await start_health_server(
            bot_id="test-bot",
            port=0,  # Random port
            sessionmaker=MagicMock(),
        )

        # Should have a runner with a site
        assert runner is not None
        await runner.cleanup()

    async def test_health_endpoint_accessible_via_http(self):
        from aiohttp.test_utils import TestClient, TestServer

        from src.bot.child.health import create_health_app

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=MagicMock(),
            degraded_features=[],
            father_available=True,
        )

        server = TestServer(app)
        client = TestClient(server)
        await client.start_server()

        try:
            resp = await client.get("/health")
            assert resp.status == 200
            data = await resp.json()
            assert data["status"] == "ok"
            assert data["bot_id"] == "test-bot"
        finally:
            await client.close()

    async def test_health_db_true_with_real_session(self):
        """Stvarna SQLAlchemy sesija mora dati db=True (ne sme `execute("SELECT 1")`)."""
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from src.bot.child.health import create_health_app, health_handler

        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        sessionmaker = async_sessionmaker(engine)

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=sessionmaker,
            degraded_features=[],
            father_available=True,
        )

        request = MagicMock()
        request.method = "GET"
        request.app = app

        resp = await health_handler(request)

        assert resp.status == 200
        data = json.loads(resp.body)
        assert data["status"] == "ok"
        assert data["db"] is True

        await engine.dispose()
