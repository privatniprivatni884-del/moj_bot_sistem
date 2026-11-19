# tests/unit/test_botops_cost_dashboard.py
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.father.botops.cost_dashboard import (
    AggregatedCosts,
    CostAlert,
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
        ModelEndpoint(
            name="test-openrouter",
            tier=ModelTier.CHEAP_PAID,
            provider="openrouter",
            model_id="google/gemma-2-9b-it:free",
            api_base="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            daily_limit=1000,
            rpm_limit=20,
            free=True,
            priority=2,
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


class MockAsyncSession:
    """Mock async SQLAlchemy session."""

    def __init__(self, execute_results=None):
        self._execute_results = execute_results or []
        self._execute_index = 0

    async def execute(self, query):
        if self._execute_index < len(self._execute_results):
            result = self._execute_results[self._execute_index]
            self._execute_index += 1
            return result
        # Return a mock result with empty scalars
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        return mock_result

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


def create_cost_log_mock(bot_id, model, tier, tokens_in, tokens_out, cost_usd, created_at=None):
    """Create a mock cost log object with proper attributes."""
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    mock = MagicMock()
    mock.bot_id = bot_id
    mock.model_name = model
    mock.tokens_in = tokens_in
    mock.tokens_out = tokens_out
    # cost_usd is calculated, not stored
    mock.created_at = created_at
    return mock


class TestCostDashboard:
    """Tests for CostDashboard core functionality."""

    @pytest.mark.asyncio
    async def test_cost_dashboard_creates_snapshots(self, cost_dashboard, mock_db_cfg):
        """Test get_current_snapshot returns list of CostSnapshot objects."""
        # Mock session with cost data
        now = datetime.now(timezone.utc)
        session = MockAsyncSession()

        mock_log1 = create_cost_log_mock("bot1", "llama-3.1-8b-instant", "free_fast", 1000, 500, 0.001, now)
        mock_log2 = create_cost_log_mock("bot2", "google/gemma-2-9b-it:free", "cheap_paid", 2000, 1000, 0.002, now)

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_log1, mock_log2]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cost_dashboard._session_factory = session_factory

        snapshots = await cost_dashboard.get_current_snapshot()

        assert isinstance(snapshots, list)
        assert len(snapshots) == 2
        for s in snapshots:
            assert isinstance(s, CostSnapshot)
            assert s.cost_usd >= 0
            assert s.tokens_in >= 0
            assert s.tokens_out >= 0
            assert s.requests >= 0

    @pytest.mark.asyncio
    async def test_cost_dashboard_aggregated(self, cost_dashboard, mock_db_cfg):
        """Test get_aggregated returns AggregatedCosts with correct structure."""
        now = datetime.now(timezone.utc)

        session = MockAsyncSession()

        mock_log1 = create_cost_log_mock("bot1", "llama-3.1-8b-instant", "free_fast", 1000, 500, 0.001, now)
        mock_log2 = create_cost_log_mock("bot1", "google/gemma-2-9b-it:free", "cheap_paid", 2000, 1000, 0.002, now)

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_log1, mock_log2]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cost_dashboard._session_factory = session_factory

        agg = await cost_dashboard.get_aggregated(24)

        assert isinstance(agg, AggregatedCosts)
        assert agg.total_usd >= 0
        assert isinstance(agg.by_model, dict)
        assert isinstance(agg.by_tier, dict)
        assert isinstance(agg.by_bot, dict)
        assert agg.period_start <= agg.period_end

    @pytest.mark.asyncio
    async def test_cost_dashboard_alerts(self, cost_dashboard, mock_db_cfg):
        """Test check_alerts returns list of CostAlert objects when threshold exceeded."""
        session = MockAsyncSession()

        # gpt-4o-mini pricing: input $0.15/1M, output $0.60/1M
        # To exceed $10 daily budget: need ~20M tokens total
        # Let's use 30M input + 10M output = $4.50 + $6.00 = $10.50 > $10
        mock_log = create_cost_log_mock("bot1", "openai/gpt-4o-mini", "cheap_paid", 30000000, 10000000, 0.0, datetime.now(timezone.utc))

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_log]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cost_dashboard._session_factory = session_factory

        alerts = await cost_dashboard.check_alerts()

        assert isinstance(alerts, list)
        # Should have daily_budget_exceeded alert
        daily_alerts = [a for a in alerts if a.type == "daily_budget_exceeded"]
        assert len(daily_alerts) > 0
        assert daily_alerts[0].current_value > daily_alerts[0].threshold

    @pytest.mark.asyncio
    async def test_cost_dashboard_no_alerts_when_under_threshold(self, cost_dashboard, mock_db_cfg):
        """Test check_alerts returns empty list when under thresholds."""
        session = MockAsyncSession()

        # Free model - zero cost
        mock_log = create_cost_log_mock("bot1", "llama-3.1-8b-instant", "free_fast", 1000000, 500000, 0.0, datetime.now(timezone.utc))

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_log]
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        cost_dashboard._session_factory = session_factory

        alerts = await cost_dashboard.check_alerts()

        assert isinstance(alerts, list)
        # Free model has zero cost, should have no alerts
        assert len(alerts) == 0

    def test_cost_snapshot_dataclass(self):
        """Test CostSnapshot dataclass creation."""
        now = datetime.now(timezone.utc)
        snapshot = CostSnapshot(
            timestamp=now,
            bot_id="test-bot",
            model="test-model",
            tier="free_fast",
            tokens_in=100,
            tokens_out=50,
            cost_usd=0.001,
            requests=5,
        )
        assert snapshot.bot_id == "test-bot"
        assert snapshot.cost_usd == 0.001

    def test_aggregated_costs_dataclass(self):
        """Test AggregatedCosts dataclass creation."""
        now = datetime.now(timezone.utc)
        agg = AggregatedCosts(
            by_model={"model1": 1.0, "model2": 2.0},
            by_tier={"free_fast": 1.0, "cheap_paid": 2.0},
            by_bot={"bot1": 1.5, "bot2": 1.5},
            total_usd=3.0,
            period_start=now - timedelta(hours=24),
            period_end=now,
        )
        assert agg.total_usd == 3.0
        assert agg.by_model["model1"] == 1.0

    def test_cost_alert_dataclass(self):
        """Test CostAlert dataclass creation."""
        alert = CostAlert(
            type="daily_budget_exceeded",
            message="Daily budget exceeded for bot1",
            current_value=15.0,
            threshold=10.0,
            bot_id="bot1",
            model="llama-3.1-8b-instant",
        )
        assert alert.type == "daily_budget_exceeded"
        assert alert.current_value == 15.0
        assert alert.bot_id == "bot1"
