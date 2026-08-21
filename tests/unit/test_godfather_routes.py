from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.godfather.routes import routes


@pytest.fixture(autouse=True)
def _set_test_master_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


class TestSettingsRoutes:
    @pytest.fixture
    def settings_app(self):
        app = web.Application()
        app.add_routes(routes)
        return app

    @pytest.fixture
    def settings_app_with_db(self, settings_app):
        settings_app["db_cfg"] = MagicMock()
        return settings_app

    async def test_feature_request_invalid_json(self, aiohttp_client, settings_app):
        client = await aiohttp_client(settings_app)
        resp = await client.post(
            "/api/feature-request",
            data=b"not json",
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400
        data = await resp.json()
        assert "invalid json" in data.get("error", "")

    async def test_feature_request_no_db(self, aiohttp_client, settings_app):
        client = await aiohttp_client(settings_app)
        resp = await client.post(
            "/api/feature-request",
            json={"father_id": "f1", "child_id": "c1", "request_type": "new"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 500
        data = await resp.json()
        assert "database not configured" in data.get("error", "")

    async def test_propagate_invalid_json(self, aiohttp_client, settings_app):
        client = await aiohttp_client(settings_app)
        resp = await client.post(
            "/api/propagate-template",
            data=b"not json",
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400
        data = await resp.json()
        assert "invalid json" in data.get("error", "")

    async def test_propagate_no_db(self, aiohttp_client, settings_app):
        client = await aiohttp_client(settings_app)
        resp = await client.post(
            "/api/propagate-template",
            json={"template": "test-template"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 500
        data = await resp.json()
        assert "database not configured" in data.get("error", "")

    async def test_propagate_success(self, aiohttp_client, settings_app_with_db):
        with patch(
            "src.godfather.routes.settings.propagate_template",
            AsyncMock(
                return_value={
                    "success": True,
                    "template": "frizer",
                    "propagated_to": 2,
                    "bots": ["frizer-1", "frizer-2"],
                }
            ),
        ):
            client = await aiohttp_client(settings_app_with_db)
            resp = await client.post(
                "/api/propagate-template",
                json={"template": "frizer"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 200
        data = await resp.json()
        assert data["success"] is True
        assert data["propagated_to"] == 2
        assert data["bots"] == ["frizer-1", "frizer-2"]

    async def test_propagate_not_found(self, aiohttp_client, settings_app_with_db):
        with patch(
            "src.godfather.routes.settings.propagate_template",
            AsyncMock(return_value={"success": False, "error": "not found"}),
        ):
            client = await aiohttp_client(settings_app_with_db)
            resp = await client.post(
                "/api/propagate-template",
                json={"template": "nepostojeci"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 404
        data = await resp.json()
        assert "not found" in data.get("error", "")

    async def test_list_feature_requests_no_db(self, aiohttp_client, settings_app):
        client = await aiohttp_client(settings_app)
        resp = await client.get(
            "/api/feature-requests",
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 500
        data = await resp.json()
        assert "database not configured" in data.get("error", "")

    async def test_list_feature_requests_filtered(self, aiohttp_client, settings_app_with_db):
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute.return_value = result
        sm = MagicMock(return_value=session)
        with patch(
            "src.godfather.feature_requests.get_sessionmaker", return_value=sm
        ):
            client = await aiohttp_client(settings_app_with_db)
            resp = await client.get(
                "/api/feature-requests?implemented=true",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 200
        data = await resp.json()
        assert "feature_requests" in data
        assert data["count"] == 0

    async def test_implement_invalid_feature_id(self, aiohttp_client, settings_app):
        client = await aiohttp_client(settings_app)
        resp = await client.post(
            "/api/feature-requests/abc/implement",
            json={"implemented": True},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400
        data = await resp.json()
        assert "invalid feature_id" in data.get("error", "")

    async def test_implement_invalid_json(self, aiohttp_client, settings_app_with_db):
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute.return_value = result
        sm = MagicMock(return_value=session)
        with patch(
            "src.godfather.feature_requests.get_sessionmaker", return_value=sm
        ):
            client = await aiohttp_client(settings_app_with_db)
            resp = await client.post(
                "/api/feature-requests/1/implement",
                data=b"not json",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 404
        data = await resp.json()
        assert "not found" in data.get("error", "")

    async def test_implement_no_db(self, aiohttp_client, settings_app):
        client = await aiohttp_client(settings_app)
        resp = await client.post(
            "/api/feature-requests/1/implement",
            json={"implemented": True},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 500
        data = await resp.json()
        assert "database not configured" in data.get("error", "")
