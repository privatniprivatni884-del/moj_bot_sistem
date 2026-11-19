# tests/unit/test_botops_dashboard_routes.py
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import web

from src.father.botops.cost_dashboard import (
    AggregatedCosts,
    CostDashboard,
    CostSnapshot,
)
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


@pytest.fixture
def cost_dashboard_config():
    return {
        "sse_interval_seconds": 5,
        "history_retention_hours": 24,
        "alert_thresholds": {
            "daily_budget_usd": 10.0,
            "model_budget_usd": 5.0,
        },
    }


@pytest.fixture
def mock_db_cfg():
    return MagicMock()


@pytest.fixture
def cost_dashboard(mock_db_cfg, model_router, cost_dashboard_config):
    return CostDashboard(mock_db_cfg, model_router, cost_dashboard_config)


@pytest.fixture
def mock_cost_dashboard():
    """Create a mock CostDashboard with predefined responses."""
    dashboard = MagicMock(spec=CostDashboard)

    # Mock snapshot response
    now = datetime.now(timezone.utc)
    snapshot = CostSnapshot(
        timestamp=now,
        bot_id="bot1",
        model="llama-3.1-8b-instant",
        tier="free_fast",
        tokens_in=1000,
        tokens_out=500,
        cost_usd=0.0,
        requests=10,
    )
    dashboard.get_current_snapshot = AsyncMock(return_value=[snapshot])

    # Mock aggregated response
    agg = AggregatedCosts(
        by_model={"llama-3.1-8b-instant": 0.0},
        by_tier={"free_fast": 0.0},
        by_bot={"bot1": 0.0},
        total_usd=0.0,
        period_start=now,
        period_end=now,
    )
    dashboard.get_aggregated = AsyncMock(return_value=agg)

    # Mock alerts response
    dashboard.check_alerts = AsyncMock(return_value=[])

    return dashboard


def create_test_app(mock_cost_dashboard):
    """Create a test aiohttp app with cost dashboard routes."""
    from src.father.routes.cost_dashboard import setup_cost_dashboard_routes

    app = web.Application()
    app["botops_cost_dashboard"] = mock_cost_dashboard
    setup_cost_dashboard_routes(app)
    return app


class TestCostDashboardRoutes:
    """Tests for Cost Dashboard REST API endpoints."""

    @pytest.mark.asyncio
    async def test_cost_dashboard_snapshot_endpoint(self, mock_cost_dashboard, aiohttp_client):
        """Test GET /api/cost-dashboard/snapshot returns current snapshot."""
        app = create_test_app(mock_cost_dashboard)
        client = await aiohttp_client(app)

        resp = await client.get("/api/cost-dashboard/snapshot", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        data = await resp.json()
        assert "snapshots" in data
        assert isinstance(data["snapshots"], list)
        assert len(data["snapshots"]) == 1

        snapshot = data["snapshots"][0]
        assert snapshot["bot_id"] == "bot1"
        assert snapshot["model"] == "llama-3.1-8b-instant"
        assert snapshot["tier"] == "free_fast"
        assert snapshot["cost_usd"] == 0.0

    @pytest.mark.asyncio
    async def test_cost_dashboard_aggregated_endpoint(self, mock_cost_dashboard, aiohttp_client):
        """Test GET /api/cost-dashboard/aggregated returns aggregated costs."""
        app = create_test_app(mock_cost_dashboard)
        client = await aiohttp_client(app)

        resp = await client.get("/api/cost-dashboard/aggregated", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        data = await resp.json()
        assert "by_model" in data
        assert "by_tier" in data
        assert "by_bot" in data
        assert "total_usd" in data
        assert "period_start" in data
        assert "period_end" in data

        assert data["total_usd"] == 0.0
        assert data["by_model"]["llama-3.1-8b-instant"] == 0.0

    @pytest.mark.asyncio
    async def test_cost_dashboard_alerts_endpoint(self, mock_cost_dashboard, aiohttp_client):
        """Test GET /api/cost-dashboard/alerts returns active alerts."""
        app = create_test_app(mock_cost_dashboard)
        client = await aiohttp_client(app)

        resp = await client.get("/api/cost-dashboard/alerts", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        data = await resp.json()
        assert "alerts" in data
        assert isinstance(data["alerts"], list)

    @pytest.mark.asyncio
    async def test_cost_dashboard_aggregated_with_hours_param(self, mock_cost_dashboard, aiohttp_client):
        """Test GET /api/cost-dashboard/aggregated accepts hours query parameter."""
        app = create_test_app(mock_cost_dashboard)
        client = await aiohttp_client(app)

        resp = await client.get("/api/cost-dashboard/aggregated?hours=12", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        # Verify the hours parameter was passed
        mock_cost_dashboard.get_aggregated.assert_called_with(12)

    @pytest.mark.asyncio
    async def test_cost_dashboard_requires_auth(self, mock_cost_dashboard, aiohttp_client):
        """Test endpoints require authentication."""
        app = create_test_app(mock_cost_dashboard)
        client = await aiohttp_client(app)

        # Without auth header
        resp = await client.get("/api/cost-dashboard/snapshot")
        assert resp.status == 401

        # With invalid auth (too short)
        resp = await client.get("/api/cost-dashboard/snapshot", headers={"Authorization": "Bearer inv"})
        assert resp.status == 401

    @pytest.mark.asyncio
    async def test_cost_dashboard_sse_endpoint_exists(self, mock_cost_dashboard, aiohttp_client):
        """Test GET /api/cost-dashboard/stream returns SSE stream."""
        app = create_test_app(mock_cost_dashboard)
        client = await aiohttp_client(app)

        resp = await client.get("/api/cost-dashboard/stream", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200
        assert resp.content_type == "text/event-stream"

    @pytest.mark.asyncio
    async def test_cost_dashboard_sse_sends_data(self, mock_cost_dashboard, aiohttp_client):
        """Test SSE endpoint sends cost update events."""
        # Create a mock that yields one event then stops
        async def mock_sse_generator():
            yield {
                "type": "cost_update",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "snapshots": [],
                "aggregated": {
                    "by_model": {},
                    "by_tier": {},
                    "by_bot": {},
                    "total_usd": 0.0,
                    "period_start": datetime.now(timezone.utc).isoformat(),
                    "period_end": datetime.now(timezone.utc).isoformat(),
                },
                "alerts": [],
            }

        mock_cost_dashboard.sse_generator = mock_sse_generator

        app = create_test_app(mock_cost_dashboard)
        client = await aiohttp_client(app)

        resp = await client.get("/api/cost-dashboard/stream", headers={"Authorization": "Bearer testtoken"})
        assert resp.status == 200

        # Read first event
        text = await resp.text()
        assert "cost_update" in text


class TestCostDashboardRouteSetup:
    """Tests for route registration."""

    def test_setup_cost_dashboard_routes_registers_all_endpoints(self):
        """Test that setup function registers all 4 endpoints."""
        from src.father.routes.cost_dashboard import setup_cost_dashboard_routes

        app = web.Application()
        setup_cost_dashboard_routes(app)

        # Check routes are registered
        routes = [route for route in app.router.routes()]
        route_paths = {route.resource.canonical for route in routes}

        assert "/api/cost-dashboard/stream" in route_paths
        assert "/api/cost-dashboard/snapshot" in route_paths
        assert "/api/cost-dashboard/aggregated" in route_paths
        assert "/api/cost-dashboard/alerts" in route_paths
