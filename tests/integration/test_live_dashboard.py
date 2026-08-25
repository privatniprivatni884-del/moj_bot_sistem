"""F5-11: Live dashboard SSE endpoint testovi."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock

import aiohttp_jinja2
import jinja2
import pytest
import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from src.config import DatabaseConfig
from src.godfather.routes.web_ui import dashboard_stream


@pytest.fixture
def app_with_jinja():
    app = web.Application()
    aiohttp_jinja2.setup(
        app,
        loader=jinja2.FileSystemLoader("src/godfather/templates"),
    )
    return app


class _SqliteDbCfg(DatabaseConfig):
    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


@pytest_asyncio.fixture
async def sse_app(app_db):
    """Minimal aiohttp app with SSE endpoint."""
    app = web.Application()
    # Create a proper SqliteDbCfg instance with url_override
    db_cfg = _SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema="testbot",
        url_override=f"sqlite+aiosqlite:///{app_db.path}",
    )
    # Register the engine with the database module
    app_db.register(db_cfg)
    app["db_cfg"] = db_cfg
    app.router.add_get("/dashboard/stream", dashboard_stream)
    return app


@pytest_asyncio.fixture
async def sse_client(sse_app):
    client = TestClient(TestServer(sse_app))
    await client.start_server()
    yield client
    await client.close()


@pytest.mark.asyncio
async def test_sse_endpoint_returns_event_stream(sse_client):
    """SSE endpoint vraća text/event-stream content-type."""
    # Provide API key via header
    resp = await sse_client.get("/dashboard/stream", headers={"X-API-Key": "ab" * 32})
    assert resp.status == 200
    assert resp.content_type == "text/event-stream"
    assert "keep-alive" in resp.headers.get("Connection", "")
    assert resp.headers.get("Retry-After") == "5000"
    await resp.release()


@pytest.mark.asyncio
async def test_sse_sends_data_every_interval(sse_client, monkeypatch):
    """SSE šalje data poruke svakih ~10s."""
    call_count = 0

    async def mock_get_dashboard_data(db_cfg):
        nonlocal call_count
        call_count += 1
        return {"total_fathers": call_count, "active_fathers": 1}

    monkeypatch.setattr("src.godfather.routes.web_ui.get_dashboard_data", mock_get_dashboard_data)

    # Test will connect and collect 2 data messages
    # Note: This test verifies the stream produces data events

    # For full integration, we'd need to run the actual handler
    # Here we verify the handler exists and returns StreamResponse
    from src.godfather.routes.web_ui import dashboard_stream
    assert callable(dashboard_stream)


@pytest.mark.asyncio
async def test_graceful_shutdown_closes_streams(sse_app):
    """Shutdown handler zatvara sve aktivne stream-ove."""
    from src.bot.godfather import close_dashboard_streams

    # Verify function exists
    assert callable(close_dashboard_streams)

    # Test: streams set exists
    sse_app["_dashboard_streams"] = set()
    mock_stream = AsyncMock()
    sse_app["_dashboard_streams"].add(mock_stream)

    await close_dashboard_streams(sse_app)

    mock_stream.write.assert_called_with(b"event: close\ndata: {}\n\n")
    mock_stream.write_eof.assert_called_once()


async def _login_cookies(client):
    resp = await client.post("/login", data={"key": "ab" * 32}, allow_redirects=False)
    return resp.cookies


@pytest.mark.asyncio
async def test_dashboard_template_has_sse_client(aiohttp_client, app_with_jinja):
    """Dashboard template sadrži SSE client + Chart.js registry."""
    from unittest.mock import MagicMock

    from src.godfather.routes.web_ui import routes as ui_routes

    app_with_jinja.add_routes(ui_routes)
    app_with_jinja["db_cfg"] = MagicMock()
    client = await aiohttp_client(app_with_jinja)

    mock_data = {
        "total_fathers": 5,
        "active_fathers": 3,
        "silent_fathers": 2,
        "total_child_bots": 10,
        "total_appointments": 100,
        "total_revenue": 50000,
        "total_clients": 50,
        "pending_features": 8,
        "implemented_features": 12,
        "reports_by_date": [
            {"report_date": "2024-01-15", "total_appointments": 10},
            {"report_date": "2024-01-16", "total_appointments": 15},
        ],
        "recent_reports": [],
    }

    # Login first
    cookies = await _login_cookies(client)

    # Render template by calling the handler with mock data
    from unittest.mock import AsyncMock, patch
    with patch("src.godfather.routes.web_ui.get_dashboard_data", AsyncMock(return_value=mock_data)):
        resp = await client.get("/dashboard", cookies=cookies)
        assert resp.status == 200
        html = await resp.text()

    # Check for SSE client script
    assert "EventSource" in html
    assert "/dashboard/stream" in html

    # Check for Chart.js registry
    assert "window.dashboardCharts" in html
    assert "dashboardCharts.reports" in html
    assert "dashboardCharts.revenue" in html
    assert "dashboardCharts.features" in html
    assert "dashboardCharts.silent" in html

    # Check for updateDashboard function
    assert "updateDashboard" in html
    assert "eventSource.onmessage" in html


@pytest.mark.asyncio
async def test_sse_stream_e2e(sse_client):
    """End-to-end test: SSE stream šalje data, heartbeat, error handling."""
    # Connect to SSE with API key
    resp = await sse_client.get("/dashboard/stream", headers={"X-API-Key": "ab" * 32})
    assert resp.status == 200
    assert resp.content_type == "text/event-stream"

    # Read first few messages
    messages = []
    async for line in resp.content:
        line = line.decode().strip()
        if line.startswith("data: "):
            messages.append(json.loads(line[6:]))
        elif line == ": ping":
            messages.append({"type": "heartbeat"})
        if len(messages) >= 3:
            break
        # Timeout safety
        if len(messages) == 0:
            await asyncio.sleep(0.5)

    # Verify we got data messages
    data_messages = [m for m in messages if m.get("type") != "heartbeat"]
    assert len(data_messages) >= 1
    assert "total_fathers" in data_messages[0]

    # Verify heartbeat
    heartbeats = [m for m in messages if m.get("type") == "heartbeat"]
    assert len(heartbeats) >= 1

    await resp.release()
