from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.father.routes import routes


@pytest.fixture
def publisher_app():
    app = web.Application()
    app.add_routes(routes)
    app["db_cfg"] = MagicMock()
    return app


class TestCreateBotRoute:
    async def test_requires_auth(self, aiohttp_client, publisher_app):
        client = await aiohttp_client(publisher_app)
        resp = await client.post("/api/create-bot", json={})
        assert resp.status == 401

    async def test_create_bot_success(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.create_bot",
                new=AsyncMock(
                    return_value={"success": True, "bot_id": "new-bot", "hosting": "client"}
                ),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/create-bot",
                json={
                    "bot_id": "new-bot",
                    "token": "secret",
                    "owner_telegram_id": 42,
                    "template": "frizer",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 200
        data = await resp.json()
        assert data["success"] is True
        assert data["bot_id"] == "new-bot"

    async def test_create_bot_duplicate_409(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.create_bot",
                new=AsyncMock(return_value={"success": False, "error": "duplicate", "code": 409}),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/create-bot",
                json={
                    "bot_id": "dup",
                    "token": "secret",
                    "owner_telegram_id": 42,
                    "template": "frizer",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 409

    async def test_create_bot_invalid_400(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.create_bot",
                new=AsyncMock(
                    return_value={"success": False, "error": "neispravan bot_id", "code": 400}
                ),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/create-bot",
                json={
                    "bot_id": "Bad ID",
                    "token": "secret",
                    "owner_telegram_id": 42,
                    "template": "frizer",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_missing_fields_400(self, aiohttp_client, publisher_app):
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/create-bot",
                json={"bot_id": "new-bot"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_invalid_json_400(self, aiohttp_client, publisher_app):
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/create-bot",
                data=b"not json",
                headers={"Content-Type": "application/json", "X-API-Key": "test-key"},
            )
        assert resp.status == 400


class TestPublishProfileRoute:
    async def test_requires_auth(self, aiohttp_client, publisher_app):
        client = await aiohttp_client(publisher_app)
        resp = await client.post("/api/publish-profile", json={})
        assert resp.status == 401

    async def test_publish_profile_success(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.publish_profile",
                new=AsyncMock(
                    return_value={
                        "services_created": 3,
                        "owner": 42,
                        "employees": ["Ana", "Marko"],
                    }
                ),
            ) as mock_publish,
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/publish-profile",
                json={
                    "bot_id": "new-bot",
                    "owner_telegram_id": 42,
                    "template": "frizer",
                    "employees": [{"name": "Ana"}],
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 200
        data = await resp.json()
        assert data["services_created"] == 3
        assert data["employees"] == ["Ana", "Marko"]
        mock_publish.assert_awaited_once()
        args, _ = mock_publish.await_args
        assert args[0] == "new-bot"
        assert args[1] == 42
        assert args[2] == "frizer"
        assert args[3] == [{"name": "Ana"}]

    async def test_missing_fields_400(self, aiohttp_client, publisher_app):
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/publish-profile",
                json={"bot_id": "new-bot"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_invalid_json_400(self, aiohttp_client, publisher_app):
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/publish-profile",
                data=b"not json",
                headers={"Content-Type": "application/json", "X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_missing_template_404(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.publish_profile",
                new=AsyncMock(side_effect=FileNotFoundError("Template 'x' not found")),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/publish-profile",
                json={
                    "bot_id": "new-bot",
                    "owner_telegram_id": 42,
                    "template": "x",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 404
        data = await resp.json()
        assert "template" in data["error"]

    async def test_service_error_400(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.publish_profile",
                new=AsyncMock(side_effect=RuntimeError("neispravan bot_id")),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/publish-profile",
                json={
                    "bot_id": "los-bot",
                    "owner_telegram_id": 42,
                    "template": "frizer",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert data["error"] == "neispravan bot_id"

    async def test_invalid_bot_id_400(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.publish_profile",
                new=AsyncMock(
                    return_value={"success": False, "error": "neispravan bot_id", "code": 400}
                ),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.post(
                "/api/publish-profile",
                json={
                    "bot_id": "los-bot",
                    "owner_telegram_id": 42,
                    "template": "frizer",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert data["error"] == "neispravan bot_id"


class TestProfileRoute:
    async def test_requires_auth(self, aiohttp_client, publisher_app):
        client = await aiohttp_client(publisher_app)
        resp = await client.get("/api/profile?bot_id=new-bot")
        assert resp.status == 401

    async def test_profile_returns_data(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.get_profile",
                new=AsyncMock(
                    return_value={
                        "owner": {"telegram_id": 42, "name": "Vlasnik"},
                        "employees": ["Ana"],
                        "services": [{"name": "Sisanje", "duration_minutes": 30, "price": 15}],
                    }
                ),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.get(
                "/api/profile?bot_id=new-bot",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 200
        data = await resp.json()
        assert data["owner"]["telegram_id"] == 42
        assert data["employees"] == ["Ana"]
        assert data["services"][0]["name"] == "Sisanje"

    async def test_missing_bot_id_400(self, aiohttp_client, publisher_app):
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            client = await aiohttp_client(publisher_app)
            resp = await client.get(
                "/api/profile",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_profile_service_error_400(self, aiohttp_client, publisher_app):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.bot_publisher.get_profile",
                new=AsyncMock(side_effect=RuntimeError("neispravan bot_id")),
            ),
        ):
            client = await aiohttp_client(publisher_app)
            resp = await client.get(
                "/api/profile?bot_id=los-bot",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert data["error"] == "neispravan bot_id"
