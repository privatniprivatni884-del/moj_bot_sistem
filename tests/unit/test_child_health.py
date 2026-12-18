"""Tests for child bot health endpoint."""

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
        assert resp.status == 503
        data = json.loads(resp.body)
        assert data["status"] == "error"
        assert data["bot_id"] == "test-bot"
        assert data["db"] is False
        assert data["father"] is True
        assert data["degraded_features"] == []

    async def test_health_returns_503_when_father_down(self):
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

        # Call the handler directly
        resp = await health_handler(request)

        # Check response
        assert resp.status == 503
        data = json.loads(resp.body)
        assert data["status"] == "error"
        assert data["bot_id"] == "test-bot"
        assert data["db"] is True
        assert data["father"] is False
        assert data["degraded_features"] == []

    async def test_health_db_true_with_real_session(self, tmp_db_path):
        """Stvarna SQLAlchemy sesija mora dati db=True (ne sme `execute("SELECT 1")`)."""
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

        from src.bot.child.health import create_health_app

        engine = create_async_engine(tmp_db_path)
        sessionmaker = async_sessionmaker(engine)

        app = create_health_app(
            bot_id="test-bot",
            sessionmaker=sessionmaker,
            degraded_features=[],
            father_available=True,
        )

        from aiohttp.test_utils import TestClient, TestServer

        server = TestServer(app)
        client = TestClient(server)
        await client.start_server()

        try:
            resp = await client.get("/health")
            assert resp.status == 200
            data = await resp.json()
            assert data["status"] == "ok"
            assert data["bot_id"] == "test-bot"
            assert data["db"] is True
        finally:
            await client.close()
