from __future__ import annotations

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from src.father.routes.health import health as father_health
from src.godfather.routes.health import health as godfather_health


def _make_health_app(handler) -> web.Application:
    app = web.Application()
    app.router.add_get("/health", handler)
    return app


@pytest.fixture
async def father_client() -> TestClient:
    server = TestServer(_make_health_app(father_health))
    client = TestClient(server)
    await client.start_server()
    yield client
    await client.close()


@pytest.fixture
async def godfather_client() -> TestClient:
    server = TestServer(_make_health_app(godfather_health))
    client = TestClient(server)
    await client.start_server()
    yield client
    await client.close()


class TestFatherHealthEndpoint:
    async def test_health_returns_db_uptime_version(self, father_client):
        resp = await father_client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert "db" in data
        assert isinstance(data["db"], bool)
        assert "uptime_s" in data
        assert isinstance(data["uptime_s"], int)
        assert data["version"] == "0.1.0"

    async def test_health_method_not_allowed(self, father_client):
        resp = await father_client.post("/health")
        assert resp.status == 405


class TestGodfatherHealthEndpoint:
    async def test_health_returns_db_uptime_version(self, godfather_client):
        resp = await godfather_client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert "db" in data
        assert isinstance(data["db"], bool)
        assert "uptime_s" in data
        assert isinstance(data["uptime_s"], int)
        assert data["version"] == "0.1.0"

    async def test_health_method_not_allowed(self, godfather_client):
        resp = await godfather_client.post("/health")
        assert resp.status == 405
