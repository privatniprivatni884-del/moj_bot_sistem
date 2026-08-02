from __future__ import annotations

import sys
from unittest.mock import AsyncMock, MagicMock, patch

_godfather_forwarder_was_missing = "src.services.godfather_forwarder" not in sys.modules
if _godfather_forwarder_was_missing:
    _fake_gf = MagicMock()
    _fake_gf.forward_system_report = AsyncMock()
    _fake_gf.forward_pending_feature_requests = AsyncMock()
    sys.modules["src.services.godfather_forwarder"] = _fake_gf

import pytest  # noqa: E402
from aiohttp import web  # noqa: E402

from src.father.routes.feature_requests import (  # noqa: E402
    handle_feature_request_push,
)


@pytest.fixture(autouse=True, scope="module")
def _cleanup_godfather_forwarder_module():
    yield
    if _godfather_forwarder_was_missing:
        sys.modules.pop("src.services.godfather_forwarder", None)
        sys.modules.pop("src.father.routes.forwarder", None)


@pytest.fixture
def feature_request_app():
    app = web.Application()
    app.router.add_post("/api/feature-request", handle_feature_request_push)
    app["db_cfg"] = MagicMock()
    return app


@pytest.fixture
def mock_session():
    session = AsyncMock()
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    return session, cm


@pytest.fixture
def mock_sessionmaker(mock_session):
    _, cm = mock_session
    sm = MagicMock(return_value=cm)
    return sm


class TestFeatureRequestRoute:
    async def test_missing_fields_returns_400(self, aiohttp_client, feature_request_app):
        client = await aiohttp_client(feature_request_app)
        resp = await client.post("/api/feature-request", json={"child_bot_id": "bot1"})
        assert resp.status == 400
        data = await resp.json()
        assert "error" in data

    async def test_invalid_json_returns_400(self, aiohttp_client, feature_request_app):
        client = await aiohttp_client(feature_request_app)
        resp = await client.post(
            "/api/feature-request",
            data="not json",
            headers={"Content-Type": "application/json"},
        )
        assert resp.status == 400
        data = await resp.json()
        assert data["error"] == "invalid JSON"

    @patch("src.father.routes.feature_requests.get_sessionmaker")
    @patch("src.father.routes.feature_requests.upsert_feature_request", new_callable=AsyncMock)
    async def test_valid_body_returns_200(
        self, mock_upsert, mock_get_sm, aiohttp_client, feature_request_app, mock_sessionmaker
    ):
        mock_get_sm.return_value = mock_sessionmaker
        client = await aiohttp_client(feature_request_app)
        resp = await client.post(
            "/api/feature-request",
            json={
                "child_bot_id": "bot1",
                "request_type": "booking",
                "description": "test desc",
            },
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        mock_upsert.assert_awaited_once()

    @patch("src.father.routes.feature_requests.get_sessionmaker")
    @patch("src.father.routes.feature_requests.upsert_feature_request", new_callable=AsyncMock)
    async def test_valid_body_with_created_at_returns_200(
        self, mock_upsert, mock_get_sm, aiohttp_client, feature_request_app, mock_sessionmaker
    ):
        mock_get_sm.return_value = mock_sessionmaker
        client = await aiohttp_client(feature_request_app)
        resp = await client.post(
            "/api/feature-request",
            json={
                "child_bot_id": "bot1",
                "request_type": "booking",
                "description": "test desc",
                "created_at": "2026-01-01T00:00:00+00:00",
            },
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        mock_upsert.assert_awaited_once()
        call_kwargs = mock_upsert.call_args.kwargs
        assert call_kwargs["created_at"] is not None
