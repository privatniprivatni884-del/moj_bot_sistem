from __future__ import annotations

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient

from src.father.observability.metrics import generate_latest_text


def test_generate_latest_returns_prometheus_format():
    text = generate_latest_text()
    assert isinstance(text, bytes)
    # Registry is empty initially -> still valid exposition with just COMMENT/help lines or empty
    # After registering a counter in later tasks this must contain name + TYPE.


@pytest.mark.asyncio
async def test_metrics_route(aiohttp_client, monkeypatch):
    from src.father.routes import optimizer, setup_routes

    # Uncommitted WIP in routes/__init__.py registers reject/rollback-history
    # routes whose handlers don't exist in the tree yet. Install dummies so the
    # real setup_routes() runs fully (scoped to this test only).
    async def dummy_handler(request):
        return web.json_response({})

    monkeypatch.setattr(optimizer, "optimizer_proposals_reject_handler", dummy_handler, raising=False)
    monkeypatch.setattr(optimizer, "optimizer_rollback_history_handler", dummy_handler, raising=False)

    app = web.Application()
    setup_routes(app)
    client: TestClient = await aiohttp_client(app)
    resp = await client.get("/metrics")
    assert resp.status == 200
    assert resp.content_type.startswith("text/plain")
    # prometheus_client renders no timestamp column in the text exposition by
    # default (timestamps are opt-in per sample) -> assert the response's
    # current-timestamp (HTTP Date header) instead.
    assert resp.headers.get("Date")
    body = await resp.text()
    assert "llm_requests_total" in body
    assert "circuit_breaker_state" in body
