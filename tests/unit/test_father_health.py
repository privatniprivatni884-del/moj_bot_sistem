from __future__ import annotations

import pytest
from aiohttp import web

from src.father.routes.health import health


@pytest.fixture
def father_health_app():
    app = web.Application()
    app.router.add_get("/health", health)
    return app


class TestFatherHealthRoute:
    async def test_health_returns_200_with_status_ok(self, aiohttp_client, father_health_app):
        client = await aiohttp_client(father_health_app)
        resp = await client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert "db" in data
        assert "uptime_s" in data
        assert data["version"] == "0.1.0"

    async def test_health_method_not_allowed(self, aiohttp_client, father_health_app):
        client = await aiohttp_client(father_health_app)
        resp = await client.post("/health")
        assert resp.status == 405
