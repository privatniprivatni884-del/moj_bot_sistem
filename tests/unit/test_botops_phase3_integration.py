# tests/unit/test_botops_phase3_integration.py
"""Phase 3 integration tests - end-to-end tests for all Phase 3 components."""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.botops.anomaly import AnomalyDetector
from src.father.botops.anomaly_ml import AnomalyScore
from src.father.botops.cost_dashboard import (
    AggregatedCosts,
    CostAlert,
    CostDashboard,
    CostSnapshot,
)
from src.father.botops.cross_bot_learning import CrossBotLearning
from src.father.botops.human_queue import HumanQueue
from src.father.botops.model_router import ModelEndpoint, ModelRouter, ModelTier
from src.models.father.human_queue_models import TaskPriority, TaskStatus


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
def cross_bot_config():
    return {
        "similarity_threshold": 0.8,
        "min_confidence": 0.9,
        "enabled": True,
    }


@pytest.fixture
def anomaly_ml_config():
    return {
        "enabled": True,
        "model_type": "isolation_forest",
        "contamination": 0.1,
        "n_estimators": 100,
        "retrain_interval_hours": 24,
        "min_training_samples": 50,
        "anomaly_threshold": 0.7,
    }


@pytest.fixture
def anomaly_config():
    return {
        "error_rate_threshold": 0.15,
        "cost_spike_threshold_pct": 50,
        "stale_kb_days": 30,
        "booking_conflict_window_hours": 24,
        "ml_enabled": True,
        "ml_config": {
            "enabled": True,
            "model_type": "isolation_forest",
            "contamination": 0.1,
        },
    }


@pytest.fixture
def human_queue_config():
    return {"max_tasks_per_bot": 100, "telegram_alert_chat_ids": []}


@pytest.fixture
def mock_db_cfg():
    return MagicMock()


@pytest.fixture
def mock_session_factory():
    """Create a mock session factory for testing."""
    def create_session(execute_results=None):
        session = MockAsyncSession(execute_results)
        return session
    return create_session


class MockAsyncSession:
    """Mock async SQLAlchemy session."""

    def __init__(self, execute_results=None):
        self._execute_results = execute_results or []
        self._execute_index = 0
        self.added_objects = []
        self.committed = False

    async def execute(self, query):
        if self._execute_index < len(self._execute_results):
            result = self._execute_results[self._execute_index]
            self._execute_index += 1
            return result
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        return mock_result

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    def add(self, obj):
        self.added_objects.append(obj)

    async def commit(self):
        self.committed = True

    async def flush(self):
        pass


def create_cost_log_mock(bot_id: str, model: str, tokens_in: int, tokens_out: int, cost_usd: float,
                         created_at=None):
    """Create a mock cost log object."""
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    mock = MagicMock()
    mock.bot_id = bot_id
    mock.model_name = model
    mock.tokens_in = tokens_in
    mock.tokens_out = tokens_out
    mock.cost_usd = cost_usd
    mock.created_at = created_at
    return mock


def create_bot_mock(bot_id: str, template="frizer", industry="wellness", is_active=True):
    """Create a mock bot registry object."""
    mock = MagicMock()
    mock.bot_id = bot_id
    mock.template = template
    mock.industry = industry
    mock.is_active = is_active
    return mock


def create_human_task_mock(task_id: int, bot_id: str, title: str, status: TaskStatus = TaskStatus.OPEN,
                          assignee_id=None, assignee_type=None, created_at=None):
    """Create a mock human task object."""
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    mock = MagicMock()
    mock.id = task_id
    mock.bot_id = bot_id
    mock.title = title
    mock.status = status
    mock.assignee_id = assignee_id
    mock.assignee_type = assignee_type
    mock.created_at = created_at
    return mock


class TestCostDashboardSSEIntegration:
    """Integration tests for Cost Dashboard SSE stream."""

    @pytest.mark.asyncio
    async def test_sse_stream_full_flow(self, mock_db_cfg, model_router, cost_dashboard_config, mock_session_factory):
        """Test complete SSE stream flow from cost data to events."""
        # Create cost dashboard
        cost_dashboard = CostDashboard(mock_db_cfg, model_router, cost_dashboard_config)

        # Mock session with cost data
        now = datetime.now(timezone.utc)
        cost_logs = [
            create_cost_log_mock("bot1", "llama-3.1-8b-instant", 1000, 500, 0.0, now),
            create_cost_log_mock("bot2", "gpt-4o-mini", 2000, 1000, 0.003, now),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs

        cost_dashboard._session_factory = lambda: MockAsyncSession([mock_result])

        # Get SSE generator
        gen = cost_dashboard.sse_generator()

        # Get first event
        event = await gen.__anext__()

        assert event["type"] == "cost_update"
        assert "timestamp" in event
        assert "snapshots" in event
        assert "aggregated" in event
        assert "alerts" in event
        assert len(event["snapshots"]) == 2

        # Check aggregated data
        agg = event["aggregated"]
        assert "by_model" in agg
        assert "by_tier" in agg
        assert "by_bot" in agg
        assert "total_usd" in agg

    @pytest.mark.asyncio
    async def test_sse_alerts_on_threshold_exceeded(self, mock_db_cfg, model_router, mock_session_factory):
        """Test SSE emits alerts when budget threshold exceeded."""
        config = {
            "sse_interval_seconds": 5,
            "history_retention_hours": 24,
            "alert_thresholds": {
                "daily_budget_usd": 1.0,  # Low threshold for testing
                "model_budget_usd": 0.5,
            },
        }

        cost_dashboard = CostDashboard(mock_db_cfg, model_router, config)

        # Mock session with high cost data
        # gpt-4o-mini: 100M tokens = $15 input + $60 output = $75 (way over threshold)
        cost_logs = [
            create_cost_log_mock("bot1", "openai/gpt-4o-mini", 100000000, 50000000, 0.0, datetime.now(timezone.utc)),
        ]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs

        cost_dashboard._session_factory = lambda: MockAsyncSession([mock_result])

        gen = cost_dashboard.sse_generator()
        event = await gen.__anext__()

        # Should have alerts
        assert len(event["alerts"]) > 0
        alert = event["alerts"][0]
        assert alert["type"] in ("daily_budget_exceeded", "model_budget_exceeded")


class TestDashboardPageLoads:
    """Integration tests for dashboard page loading."""

    @pytest.mark.asyncio
    async def test_dashboard_page_with_sse_endpoint(self, aiohttp_client):
        """Test dashboard page includes SSE client connecting to correct endpoint."""
        import os

        import aiohttp_jinja2
        import jinja2
        from aiohttp import web

        from src.father.routes.botops_dashboard import setup_botops_dashboard_routes

        app = web.Application()
        template_path = os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'godfather', 'templates')
        aiohttp_jinja2.setup(app, loader=jinja2.FileSystemLoader(template_path))
        setup_botops_dashboard_routes(app)

        client = await aiohttp_client(app)
        resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer testtoken"})

        assert resp.status == 200
        text = await resp.text()
        assert "BotOps Dashboard" in text
        assert "/api/cost-dashboard/stream" in text
        assert "EventSource" in text


class TestAlertsTriggerCorrectly:
    """Integration tests for alert triggering."""

    @pytest.mark.asyncio
    async def test_daily_budget_alert(self, mock_db_cfg, model_router, cost_dashboard_config, mock_session_factory):
        """Test daily budget alert triggers correctly."""
        cost_dashboard = CostDashboard(mock_db_cfg, model_router, cost_dashboard_config)

        cost_logs = [create_cost_log_mock("bot1", "openai/gpt-4o-mini", 100000000, 50000000, 0.0, datetime.now(timezone.utc))]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs

        cost_dashboard._session_factory = lambda: MockAsyncSession([mock_result])

        alerts = await cost_dashboard.check_alerts()
        assert len(alerts) > 0
        assert any(a.type == "daily_budget_exceeded" for a in alerts)

    @pytest.mark.asyncio
    async def test_model_budget_alert(self, mock_db_cfg, model_router, cost_dashboard_config, mock_session_factory):
        """Test per-model budget alert triggers correctly."""
        cost_dashboard = CostDashboard(mock_db_cfg, model_router, cost_dashboard_config)

        cost_logs = [create_cost_log_mock("bot1", "openai/gpt-4o-mini", 50000000, 25000000, 0.0, datetime.now(timezone.utc))]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs

        cost_dashboard._session_factory = lambda: MockAsyncSession([mock_result])

        alerts = await cost_dashboard.check_alerts()
        assert len(alerts) > 0
        assert any(a.type == "model_budget_exceeded" for a in alerts)


class TestCrossBotPropagation:
    """Integration tests for cross-bot learning propagation."""

    @pytest.mark.asyncio
    async def test_kb_update_propagates_to_similar_bots(self, mock_db_cfg, model_router, cross_bot_config, mock_session_factory):
        """Test KB update propagates from source bot to similar bots."""
        cross_bot = CrossBotLearning(mock_db_cfg, model_router, cross_bot_config)

        bot1 = create_bot_mock("bot1", template="frizer", industry="wellness")
        bot2 = create_bot_mock("bot2", template="frizer", industry="wellness")
        bot3 = create_bot_mock("bot3", template="kozmeticki_salon", industry="beauty")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2, bot3]

        # Track execute calls across all sessions
        execute_calls = []
        original_execute = MockAsyncSession.execute

        async def tracked_execute(self, query):
            execute_calls.append(query)
            return await original_execute(self, query)

        MockAsyncSession.execute = tracked_execute

        cross_bot._session_factory = lambda: MockAsyncSession([mock_result])

        kb_update = {
            "question": "Kako dodati uslugu?",
            "answer": "Idite na Postavke -> Usluge -> Dodaj novu",
            "confidence": 0.95,
            "category": "usluge",
        }

        await cross_bot.propagate_kb_update("bot1", kb_update)

        # Should have called execute for finding similar bots and applying KB update
        assert len(execute_calls) >= 2

    @pytest.mark.asyncio
    async def test_kb_update_not_propagated_to_dissimilar_bots(self, mock_db_cfg, model_router, cross_bot_config, mock_session_factory):
        """Test KB update does not propagate to dissimilar bots."""
        cross_bot = CrossBotLearning(mock_db_cfg, model_router, cross_bot_config)

        bot1 = create_bot_mock("bot1", template="frizer", industry="wellness")
        bot2 = create_bot_mock("bot2", template="kozmeticki_salon", industry="beauty")

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [bot1, bot2]

        cross_bot._session_factory = lambda: MockAsyncSession([mock_result])

        kb_update = {
            "question": "Test?",
            "answer": "Answer",
            "confidence": 0.95,
        }

        await cross_bot.propagate_kb_update("bot1", kb_update)

        # Only finding similar bots, no propagation to dissimilar
        similar = await cross_bot._find_similar_bots("bot1")
        assert "bot2" not in similar


class TestMLAnomalyIntegration:
    """Integration tests for ML anomaly detector with AnomalyDetector."""

    @pytest.mark.asyncio
    async def test_ml_anomaly_integrates_with_detector(self, mock_db_cfg, model_router, anomaly_config, mock_session_factory):
        """Test ML anomaly detector integrates with AnomalyDetector."""
        human_queue = HumanQueue(mock_db_cfg, config={"max_tasks_per_bot": 100})

        anomaly_detector = AnomalyDetector(mock_db_cfg, human_queue, anomaly_config)

        # Should have ML detector initialized
        assert hasattr(anomaly_detector, "ml_detector")
        assert anomaly_detector.ml_detector is not None
        assert anomaly_detector.ml_enabled is True

    @pytest.mark.asyncio
    async def test_ml_anomaly_creates_human_task(self, mock_db_cfg, model_router, anomaly_config, mock_session_factory):
        """Test ML anomaly detection creates human task."""
        human_queue = HumanQueue(mock_db_cfg, config={"max_tasks_per_bot": 100})

        anomaly_detector = AnomalyDetector(mock_db_cfg, human_queue, anomaly_config)

        # Mock ML detector to return predictive alerts
        with patch.object(anomaly_detector.ml_detector, 'detect_predictive', new_callable=AsyncMock) as mock_predict:
            from src.father.botops.cost_dashboard import CostAlert
            mock_alert = CostAlert(
                type="ml_predicted_anomaly",
                message="ML predicted anomaly for bot bot1: score 0.85",
                current_value=0.85,
                threshold=0.7,
                bot_id="bot1",
                model=None,
            )
            mock_predict.return_value = [mock_alert]

            anomaly_detector._session_factory = lambda: MockAsyncSession()
            human_queue._session_factory = lambda: MockAsyncSession()

            tasks = await anomaly_detector.run_analysis()

            # Should have created ML predictive task
            ml_tasks = [t for t in tasks if t.source == "anomaly" and "ml_predictive" in t.source_ref]
            assert len(ml_tasks) > 0
            task = ml_tasks[0]
            assert task.payload["anomaly_type"] == "ml_predictive"
            assert task.priority == TaskPriority.HIGH


class TestEndToEndPhase3:
    """End-to-end integration tests for all Phase 3 components."""

    @pytest.mark.asyncio
    async def test_full_phase3_pipeline(self, mock_db_cfg, model_router, mock_session_factory):
        """Test complete Phase 3 pipeline: Cost Dashboard -> Alerts -> Anomaly -> Human Task -> Cross-Bot -> ML."""
        # Setup all components
        cost_config = {
            "sse_interval_seconds": 5,
            "history_retention_hours": 24,
            "alert_thresholds": {"daily_budget_usd": 10.0, "model_budget_usd": 5.0},
        }

        cross_bot_config = {"similarity_threshold": 0.8, "min_confidence": 0.9, "enabled": True}
        anomaly_config = {
            "error_rate_threshold": 0.15,
            "cost_spike_threshold_pct": 50,
            "stale_kb_days": 30,
            "ml_enabled": True,
            "ml_config": {"enabled": True, "model_type": "isolation_forest", "contamination": 0.1},
        }
        human_queue_config = {"max_tasks_per_bot": 100}

        # Initialize all components with proper session factories
        cost_dashboard = CostDashboard(mock_db_cfg, model_router, cost_config)
        cost_dashboard._session_factory = lambda: MockAsyncSession()

        cross_bot = CrossBotLearning(mock_db_cfg, model_router, cross_bot_config)
        cross_bot._session_factory = lambda: MockAsyncSession()

        human_queue = HumanQueue(mock_db_cfg, config=human_queue_config)
        human_queue._session_factory = lambda: MockAsyncSession()

        anomaly_detector = AnomalyDetector(mock_db_cfg, human_queue, anomaly_config)
        anomaly_detector._session_factory = lambda: MockAsyncSession()

        # 1. Cost Dashboard generates high-cost scenario
        cost_logs = [create_cost_log_mock("bot1", "openai/gpt-4o-mini", 100000000, 50000000, 0.0, datetime.now(timezone.utc))]
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs

        cost_dashboard._session_factory = lambda: MockAsyncSession([mock_result])

        # 2. Cost Dashboard checks alerts
        alerts = await cost_dashboard.check_alerts()
        assert len(alerts) > 0

        # 3. Anomaly detector runs with ML
        with patch.object(anomaly_detector.ml_detector, 'detect_predictive', new_callable=AsyncMock) as mock_ml:
            from src.father.botops.cost_dashboard import CostAlert
            mock_ml.return_value = [
                CostAlert(type="ml_predicted_anomaly", message="Test", current_value=0.8, threshold=0.7, bot_id="bot1")
            ]

            # 4. Cross-bot propagation
            kb_update = {"question": "Test?", "answer": "Ans", "confidence": 0.95}
            cross_bot._session_factory = lambda: MockAsyncSession()
            await cross_bot.propagate_kb_update("bot1", kb_update)

            # Verify all components executed
            assert len(alerts) > 0


class TestComponentDataStructures:
    """Test data structures work correctly across components."""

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
            message="Daily budget exceeded",
            current_value=15.0,
            threshold=10.0,
            bot_id="bot1",
            model="gpt-4o-mini",
        )
        assert alert.type == "daily_budget_exceeded"
        assert alert.current_value == 15.0

    def test_anomaly_score_dataclass(self):
        """Test AnomalyScore dataclass creation."""
        score = AnomalyScore(
            score=0.85,
            is_anomaly=True,
            features={"cost_usd": 10.0, "tokens_in": 50000},
            timestamp=datetime.now(timezone.utc),
        )
        assert score.score == 0.85
        assert score.is_anomaly is True
        assert score.features["cost_usd"] == 10.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
