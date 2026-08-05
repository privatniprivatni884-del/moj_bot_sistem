from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


class TestFeatureRequestAlert:
    async def test_calls_notify_on_new_feature_request(self, aiohttp_client):
        from src.godfather.routes.settings import routes

        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        app["_telegram_bot"] = AsyncMock()
        app["_owner_id"] = 5718409587
        client = await aiohttp_client(app)

        with (
            patch("src.godfather.routes.settings.get_sessionmaker"),
            patch(
                "src.godfather.routes.settings.notify_feature_request",
                AsyncMock(),
            ) as mock_notify,
        ):
            resp = await client.post(
                "/api/feature-request",
                json={
                    "father_id": "F1",
                    "child_id": "C1",
                    "request_type": "feature",
                    "description": "test alert",
                },
                headers={"X-API-Key": "test-key"},
            )
            assert resp.status == 200
            mock_notify.assert_awaited_once()

    async def test_response_ok_without_telegram_bot(self, aiohttp_client):
        from src.godfather.routes.settings import routes

        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        client = await aiohttp_client(app)

        with patch("src.godfather.routes.settings.get_sessionmaker"):
            resp = await client.post(
                "/api/feature-request",
                json={
                    "father_id": "F2",
                    "child_id": "C2",
                    "request_type": "bug",
                    "description": "no bot",
                },
                headers={"X-API-Key": "test-key"},
            )
            assert resp.status == 200

    async def test_notify_failure_does_not_block_response(self, aiohttp_client):
        from src.godfather.routes.settings import routes

        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        app["_telegram_bot"] = AsyncMock()
        app["_owner_id"] = 5718409587
        client = await aiohttp_client(app)

        with (
            patch("src.godfather.routes.settings.get_sessionmaker"),
            patch(
                "src.godfather.routes.settings.notify_feature_request",
                AsyncMock(side_effect=RuntimeError("network error")),
            ),
        ):
            resp = await client.post(
                "/api/feature-request",
                json={
                    "father_id": "F3",
                    "child_id": "C3",
                    "request_type": "feature",
                    "description": "fail alert",
                },
                headers={"X-API-Key": "test-key"},
            )
            assert resp.status == 200
