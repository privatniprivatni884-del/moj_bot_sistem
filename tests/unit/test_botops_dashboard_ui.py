# tests/unit/test_botops_dashboard_ui.py
import os

import aiohttp_jinja2
import jinja2
import pytest
from aiohttp import web

from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier


@pytest.fixture
def model_chain():
    return [
        ModelEndpoint(
            name="test-groq",
            tier=ModelTier.FREE_FAST,
            provider="groq",
            model_id="llama-3.1-8b-instant",
            api_base="https://api.groq.com/openai/v1",
            api_key_env="GROQ_API_KEY",
            daily_limit=14400,
            rpm_limit=30,
            free=True,
            priority=1,
        ),
    ]


@pytest.fixture
def model_router(model_chain):
    return ModelRouter(model_chain=model_chain, db_cfg=None)


def create_test_app():
    """Create a test aiohttp app with botops dashboard routes."""
    from src.father.routes.botops_dashboard import setup_botops_dashboard_routes

    app = web.Application()
    # Set up Jinja2 template engine
    template_path = os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'godfather', 'templates')
    aiohttp_jinja2.setup(app, loader=jinja2.FileSystemLoader(template_path))
    setup_botops_dashboard_routes(app)
    return app


class TestBotOpsDashboardUI:
    """Tests for BotOps Dashboard UI page."""

    @pytest.mark.asyncio
    async def test_botops_dashboard_page_loads(self, aiohttp_client):
        """Test GET /dashboard/botops returns the dashboard page."""
        app = create_test_app()
        client = await aiohttp_client(app)

        resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        text = await resp.text()
        assert "BotOps Dashboard" in text
        assert "botops-dashboard" in text
        assert "cost-by-model" in text
        assert "cost-by-tier" in text
        assert "cost-by-bot" in text
        assert "model-health" in text
        assert "circuit-breakers" in text
        assert "anomaly-status" in text
        assert "human-tasks" in text
        assert "guidance-stats" in text

    @pytest.mark.asyncio
    async def test_botops_dashboard_requires_auth(self, aiohttp_client):
        """Test dashboard page requires authentication."""
        app = create_test_app()
        client = await aiohttp_client(app)

        # Without auth header
        resp = await client.get("/dashboard/botops")
        assert resp.status == 401

        # With invalid auth (too short)
        resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer inv"})
        assert resp.status == 401

    @pytest.mark.asyncio
    async def test_botops_dashboard_has_sse_client(self, aiohttp_client):
        """Test dashboard page includes SSE client JavaScript."""
        app = create_test_app()
        client = await aiohttp_client(app)

        resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        text = await resp.text()
        assert "EventSource" in text
        assert "/api/cost-dashboard/stream" in text
        assert "sse-status" in text
        assert "onmessage" in text
        assert "onerror" in text

    @pytest.mark.asyncio
    async def test_botops_dashboard_has_cost_widgets(self, aiohttp_client):
        """Test dashboard page includes cost widget placeholders."""
        app = create_test_app()
        client = await aiohttp_client(app)

        resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        text = await resp.text()
        # Check for widget containers
        assert 'id="cost-by-model"' in text
        assert 'id="cost-by-tier"' in text
        assert 'id="cost-by-bot"' in text
        assert 'id="cost-trend"' in text
        assert 'id="total-cost"' in text

    @pytest.mark.asyncio
    async def test_botops_dashboard_has_health_widgets(self, aiohttp_client):
        """Test dashboard page includes health widget placeholders."""
        app = create_test_app()
        client = await aiohttp_client(app)

        resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        text = await resp.text()
        assert 'id="model-health"' in text
        assert 'id="circuit-breakers"' in text

    @pytest.mark.asyncio
    async def test_botops_dashboard_has_operations_widgets(self, aiohttp_client):
        """Test dashboard page includes operations widget placeholders."""
        app = create_test_app()
        client = await aiohttp_client(app)

        resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        text = await resp.text()
        assert 'id="anomaly-status"' in text
        assert 'id="human-tasks"' in text
        assert 'id="guidance-stats"' in text


class TestBotOpsDashboardRouteSetup:
    """Tests for route registration."""

    def test_setup_botops_dashboard_routes_registers_page(self):
        """Test that setup function registers the dashboard page."""
        from src.father.routes.botops_dashboard import setup_botops_dashboard_routes

        app = web.Application()
        setup_botops_dashboard_routes(app)

        # Check route is registered
        routes = [route for route in app.router.routes()]
        route_paths = {route.resource.canonical for route in routes}

        assert "/dashboard/botops" in route_paths
