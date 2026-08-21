from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.godfather.routes.settings import routes as settings_routes


@pytest.fixture(autouse=True)
def _set_master_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


def _make_app():
    app = web.Application()
    app["db_cfg"] = MagicMock()
    app.add_routes(settings_routes)
    return app


def _capturing_sm(captured: list):
    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock())
    session.commit = AsyncMock()
    session.add = captured.append
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    return MagicMock(return_value=cm)


def _payload(**overrides):
    base = {
        "father_id": "father1",
        "child_id": "frizer-e123",
        "request_type": "cancel_deadline",
        "description": "opis",
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_stores_template_from_payload(aiohttp_client):
    captured: list = []
    with (
        patch(
            "src.godfather.routes.settings.get_sessionmaker",
            return_value=_capturing_sm(captured),
        ),
        patch(
            "src.godfather.routes.settings.notify_feature_request",
            new_callable=AsyncMock,
        ),
    ):
        client = await aiohttp_client(_make_app())
        resp = await client.post(
            "/api/feature-request",
            json=_payload(template="frizer"),
            headers={"X-API-Key": "test-key"},
        )
    assert resp.status == 200
    assert captured[0].template == "frizer"


@pytest.mark.asyncio
async def test_fallback_to_child_id_prefix(aiohttp_client):
    captured: list = []
    with (
        patch(
            "src.godfather.routes.settings.get_sessionmaker",
            return_value=_capturing_sm(captured),
        ),
        patch(
            "src.godfather.routes.settings.notify_feature_request",
            new_callable=AsyncMock,
        ),
    ):
        client = await aiohttp_client(_make_app())
        resp = await client.post(
            "/api/feature-request",
            json=_payload(),
            headers={"X-API-Key": "test-key"},
        )
    assert resp.status == 200
    assert captured[0].template == "frizer"


@pytest.mark.asyncio
async def test_empty_template_when_no_dash(aiohttp_client):
    captured: list = []
    with (
        patch(
            "src.godfather.routes.settings.get_sessionmaker",
            return_value=_capturing_sm(captured),
        ),
        patch(
            "src.godfather.routes.settings.notify_feature_request",
            new_callable=AsyncMock,
        ),
    ):
        client = await aiohttp_client(_make_app())
        resp = await client.post(
            "/api/feature-request",
            json=_payload(child_id="bot123"),
            headers={"X-API-Key": "test-key"},
        )
    assert resp.status == 200
    assert captured[0].template == ""
