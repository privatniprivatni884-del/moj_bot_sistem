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

from src.father.routes.forwarder import (  # noqa: E402
    trigger_forward_feature_requests,
    trigger_forward_system_report,
)


@pytest.fixture(autouse=True, scope="module")
def _cleanup_godfather_forwarder_module():
    yield
    if _godfather_forwarder_was_missing:
        sys.modules.pop("src.services.godfather_forwarder", None)
        sys.modules.pop("src.father.routes.forwarder", None)


@pytest.fixture(autouse=True)
def _patch_forwarder_services():
    with (
        patch(
            "src.father.routes.forwarder.forward_system_report",
            new_callable=AsyncMock,
            return_value={"status": "ok"},
        ),
        patch(
            "src.father.routes.forwarder.forward_pending_feature_requests",
            new_callable=AsyncMock,
            return_value=[],
        ),
    ):
        yield


class TestForwarderRoutesAuth:
    async def test_system_report_returns_401_without_auth(self, aiohttp_client):
        app = web.Application()
        app.router.add_post(
            "/api/forward/system-report", trigger_forward_system_report
        )
        client = await aiohttp_client(app)

        resp = await client.post("/api/forward/system-report")
        assert resp.status == 401

    async def test_feature_requests_returns_401_without_auth(self, aiohttp_client):
        app = web.Application()
        app.router.add_post(
            "/api/forward/feature-requests", trigger_forward_feature_requests
        )
        client = await aiohttp_client(app)

        resp = await client.post("/api/forward/feature-requests")
        assert resp.status == 401

    async def test_system_report_returns_200_with_valid_auth(self, aiohttp_client):
        app = web.Application()
        app.router.add_post(
            "/api/forward/system-report", trigger_forward_system_report
        )
        client = await aiohttp_client(app)

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/forward/system-report", headers={"X-API-Key": "test-key"}
            )
            assert resp.status == 200

    async def test_feature_requests_returns_200_with_valid_auth(self, aiohttp_client):
        app = web.Application()
        app.router.add_post(
            "/api/forward/feature-requests", trigger_forward_feature_requests
        )
        client = await aiohttp_client(app)

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/forward/feature-requests", headers={"X-API-Key": "test-key"}
            )
            assert resp.status == 200

    async def test_system_report_calls_forwarder_with_app(self, aiohttp_client):
        app = web.Application()
        app.router.add_post(
            "/api/forward/system-report", trigger_forward_system_report
        )
        client = await aiohttp_client(app)

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.father.routes.forwarder.forward_system_report",
                new_callable=AsyncMock,
                return_value={"status": "ok"},
            ) as mock_forward,
        ):
            await client.post(
                "/api/forward/system-report", headers={"X-API-Key": "test-key"}
            )
            mock_forward.assert_called_once_with(app)

    async def test_feature_requests_calls_forwarder_with_app(self, aiohttp_client):
        app = web.Application()
        app.router.add_post(
            "/api/forward/feature-requests", trigger_forward_feature_requests
        )
        client = await aiohttp_client(app)

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.father.routes.forwarder.forward_pending_feature_requests",
                new_callable=AsyncMock,
                return_value=[],
            ) as mock_forward,
        ):
            await client.post(
                "/api/forward/feature-requests", headers={"X-API-Key": "test-key"}
            )
            mock_forward.assert_called_once_with(app)
