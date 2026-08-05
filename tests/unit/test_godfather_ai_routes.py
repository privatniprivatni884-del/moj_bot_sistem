from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.godfather.routes.ai import routes as ai_routes


@pytest.fixture(autouse=True)
def _set_master_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


@pytest.fixture
def app():
    _app = web.Application()
    _app["db_cfg"] = MagicMock()
    _app.add_routes(ai_routes)
    return _app


@pytest.fixture
def app_no_db():
    _app = web.Application()
    _app.add_routes(ai_routes)
    return _app


@pytest.mark.asyncio
async def test_pending_endpoint_returns_json(aiohttp_client, app):
    with patch(
        "src.godfather.routes.ai.get_pending_escalations", new_callable=AsyncMock, return_value=[]
    ):
        client = await aiohttp_client(app)
        resp = await client.get("/api/ai/pending", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "pending" in data
        assert data["count"] == 0


@pytest.mark.asyncio
async def test_pending_no_db(aiohttp_client, app_no_db):
    client = await aiohttp_client(app_no_db)
    resp = await client.get("/api/ai/pending", headers={"X-API-Key": "test-key"})
    assert resp.status == 500
    data = await resp.json()
    assert "no db" in data.get("error", "")


@pytest.mark.asyncio
async def test_override_decision(aiohttp_client, app):
    with patch("src.godfather.routes.ai.update_decision_status", new_callable=AsyncMock):
        client = await aiohttp_client(app)
        resp = await client.post(
            "/api/ai/decision/1/override",
            json={"status": "approved"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"


@pytest.mark.asyncio
async def test_override_decision_invalid_id(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.post(
        "/api/ai/decision/abc/override",
        json={"status": "approved"},
        headers={"X-API-Key": "test-key"},
    )
    assert resp.status == 400
    data = await resp.json()
    assert "invalid id" in data.get("error", "")


@pytest.mark.asyncio
async def test_override_decision_no_db(aiohttp_client, app_no_db):
    client = await aiohttp_client(app_no_db)
    resp = await client.post(
        "/api/ai/decision/1/override",
        json={"status": "approved"},
        headers={"X-API-Key": "test-key"},
    )
    assert resp.status == 500
    data = await resp.json()
    assert "no db" in data.get("error", "")


@pytest.mark.asyncio
async def test_cost_endpoint(aiohttp_client, app):
    with patch.object(
        __import__("src.crews.godfather.cost_tracker", fromlist=["CostTracker"]).CostTracker,
        "daily_total",
        new_callable=AsyncMock,
        return_value=0.42,
    ):
        client = await aiohttp_client(app)
        resp = await client.get("/api/ai/cost", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "daily_total" in data
        assert data["daily_total"] == 0.42


@pytest.mark.asyncio
async def test_cost_no_db(aiohttp_client, app_no_db):
    client = await aiohttp_client(app_no_db)
    resp = await client.get("/api/ai/cost", headers={"X-API-Key": "test-key"})
    assert resp.status == 500
    data = await resp.json()
    assert "no db" in data.get("error", "")


@pytest.mark.asyncio
async def test_circuit_breaker_status(aiohttp_client, app):
    client = await aiohttp_client(app)
    resp = await client.get("/api/ai/circuit-breaker", headers={"X-API-Key": "test-key"})
    assert resp.status == 200
    data = await resp.json()
    assert "state" in data
    assert data["state"] == "closed"


@pytest.mark.asyncio
async def test_audit_log(aiohttp_client, app):
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    session.execute.return_value = result
    sm = MagicMock(return_value=session)
    with patch("src.godfather.routes.ai.get_sessionmaker", return_value=sm):
        client = await aiohttp_client(app)
        resp = await client.get("/api/ai/audit", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "audit" in data
        assert data["count"] == 0


@pytest.mark.asyncio
async def test_audit_no_db(aiohttp_client, app_no_db):
    client = await aiohttp_client(app_no_db)
    resp = await client.get("/api/ai/audit", headers={"X-API-Key": "test-key"})
    assert resp.status == 500
    data = await resp.json()
    assert "no db" in data.get("error", "")


@pytest.mark.asyncio
async def test_requires_auth(aiohttp_client):
    _app = web.Application()
    _app.add_routes(ai_routes)
    client = await aiohttp_client(_app)
    resp = await client.get("/api/ai/pending")
    assert resp.status == 401
    data = await resp.json()
    assert "unauthorized" in data.get("error", "")


@pytest.mark.asyncio
async def test_wrong_key_returns_401(aiohttp_client):
    _app = web.Application()
    _app.add_routes(ai_routes)
    client = await aiohttp_client(_app)
    resp = await client.get("/api/ai/pending", headers={"X-API-Key": "wrong-key"})
    assert resp.status == 401
    data = await resp.json()
    assert "unauthorized" in data.get("error", "")
