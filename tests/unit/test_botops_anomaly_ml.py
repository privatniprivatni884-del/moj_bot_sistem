# tests/unit/test_botops_anomaly_ml.py
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.father.botops.anomaly_ml import AnomalyScore, MLAnomalyDetector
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
def mock_db_cfg():
    return MagicMock()


@pytest.fixture
def ml_detector(mock_db_cfg, anomaly_ml_config):
    return MLAnomalyDetector(mock_db_cfg, anomaly_ml_config)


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
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        return mock_result

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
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


def create_event_log_mock(bot_id: str, event_type: str, duration_ms: int = 100,
                          created_at=None):
    """Create a mock event log object."""
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    mock = MagicMock()
    mock.bot_id = bot_id
    mock.event_type = event_type
    mock.duration_ms = duration_ms
    mock.created_at = created_at
    return mock


def create_human_task_mock(bot_id: str, anomaly_type: str, created_at=None):
    """Create a mock human task object."""
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    mock = MagicMock()
    mock.bot_id = bot_id
    mock.source = "anomaly"
    mock.source_ref = anomaly_type
    mock.created_at = created_at
    return mock


class TestMLAnomalyDetector:
    """Tests for MLAnomalyDetector."""

    @pytest.mark.asyncio
    async def test_ml_detector_initialization(self, ml_detector):
        """Test ML detector initializes with correct config."""
        assert ml_detector.config["enabled"] is True
        assert ml_detector.config["model_type"] == "isolation_forest"
        assert ml_detector.config["contamination"] == 0.1
        assert ml_detector.model is None

    @pytest.mark.asyncio
    async def test_ml_detector_initialization_disabled(self, mock_db_cfg):
        """Test ML detector initialization when disabled."""
        config = {"enabled": False}
        detector = MLAnomalyDetector(mock_db_cfg, config)
        assert detector.config["enabled"] is False

    @pytest.mark.asyncio
    async def test_train_with_sufficient_data(self, ml_detector, mock_db_cfg):
        """Test training with sufficient historical data."""
        now = datetime.now(timezone.utc)
        session = MockAsyncSession()

        # Create 100 cost log entries
        cost_logs = []
        for i in range(100):
            created = now - timedelta(hours=i)
            cost_logs.append(create_cost_log_mock(
                bot_id="bot1",
                model="llama-3.1-8b-instant",
                tokens_in=1000,
                tokens_out=500,
                cost_usd=0.001,
                created_at=created
            ))

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        ml_detector._session_factory = session_factory

        # Train should succeed
        await ml_detector.train()
        assert ml_detector.model is not None

    @pytest.mark.asyncio
    async def test_train_insufficient_data(self, ml_detector, mock_db_cfg):
        """Test training with insufficient data."""
        session = MockAsyncSession()

        # Only 10 cost log entries (less than min_training_samples=50)
        cost_logs = []
        now = datetime.now(timezone.utc)
        for i in range(10):
            created = now - timedelta(hours=i)
            cost_logs.append(create_cost_log_mock(
                bot_id="bot1",
                model="llama-3.1-8b-instant",
                tokens_in=1000,
                tokens_out=500,
                cost_usd=0.001,
                created_at=created
            ))

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        ml_detector._session_factory = session_factory

        # Train should not create model due to insufficient data
        await ml_detector.train()
        assert ml_detector.model is None

    @pytest.mark.asyncio
    async def test_predict_without_model(self, ml_detector):
        """Test prediction without trained model returns 0.0."""
        score = await ml_detector.predict({"cost_usd": 1.0, "tokens_in": 1000})
        assert score == 0.0

    @pytest.mark.asyncio
    async def test_predict_with_model(self, ml_detector, mock_db_cfg):
        """Test prediction with trained model."""
        # First train the model
        now = datetime.now(timezone.utc)
        session = MockAsyncSession()
        cost_logs = []
        for i in range(100):
            created = now - timedelta(hours=i)
            cost_logs.append(create_cost_log_mock(
                bot_id="bot1",
                model="llama-3.1-8b-instant",
                tokens_in=1000,
                tokens_out=500,
                cost_usd=0.001,
                created_at=created
            ))
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        ml_detector._session_factory = session_factory

        await ml_detector.train()

        # Now predict
        metrics = {"cost_usd": 1.0, "tokens_in": 1000, "tokens_out": 500, "requests": 10}
        score = await ml_detector.predict(metrics)

        assert isinstance(score, float)
        assert 0.0 <= score <= 1.0

    @pytest.mark.asyncio
    async def test_predict_anomalous_metrics(self, ml_detector, mock_db_cfg):
        """Test prediction flags anomalous metrics."""
        # Train the model
        now = datetime.now(timezone.utc)
        session = MockAsyncSession()
        cost_logs = []
        for i in range(100):
            created = now - timedelta(hours=i)
            cost_logs.append(create_cost_log_mock(
                bot_id="bot1",
                model="llama-3.1-8b-instant",
                tokens_in=1000,
                tokens_out=500,
                cost_usd=0.001,
                created_at=created
            ))
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        ml_detector._session_factory = session_factory

        await ml_detector.train()

        # Predict with anomalous metrics (very high cost)
        metrics = {"cost_usd": 100.0, "tokens_in": 100000, "tokens_out": 50000, "requests": 1000}
        score = await ml_detector.predict(metrics)

        assert isinstance(score, float)
        # High anomaly score expected (at least 0.5)
        assert score >= 0.5

    @pytest.mark.asyncio
    async def test_detect_predictive(self, ml_detector, mock_db_cfg):
        """Test predictive anomaly detection."""
        # Train the model
        now = datetime.now(timezone.utc)
        session = MockAsyncSession()
        cost_logs = []
        for i in range(100):
            created = now - timedelta(hours=i)
            cost_logs.append(create_cost_log_mock(
                bot_id="bot1",
                model="llama-3.1-8b-instant",
                tokens_in=1000,
                tokens_out=500,
                cost_usd=0.001,
                created_at=created
            ))
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        ml_detector._session_factory = session_factory

        await ml_detector.train()

        # Detect predictive anomalies
        alerts = await ml_detector.detect_predictive()

        assert isinstance(alerts, list)
        for alert in alerts:
            assert hasattr(alert, "type")
            assert hasattr(alert, "message")
            assert hasattr(alert, "current_value")
            assert hasattr(alert, "threshold")

    @pytest.mark.asyncio
    async def test_feature_extraction(self, ml_detector):
        """Test feature extraction from metrics."""
        metrics = {
            "cost_usd": 1.5,
            "tokens_in": 2000,
            "tokens_out": 1000,
            "requests": 50,
            "error_rate": 0.1,
            "latency_ms": 500,
        }

        features = ml_detector._extract_features(metrics)

        # Returns numpy array with shape (1, n_features)
        import numpy as np
        assert isinstance(features, np.ndarray)
        assert features.shape == (1, 6)

    @pytest.mark.asyncio
    async def test_retrain_interval_check(self, ml_detector):
        """Test retrain interval checking."""
        # Should not retrain if recently trained
        ml_detector.last_trained = datetime.now(timezone.utc)
        should_retrain = ml_detector._should_retrain()
        assert should_retrain is False

        # Should retrain if never trained
        ml_detector.last_trained = None
        should_retrain = ml_detector._should_retrain()
        assert should_retrain is True

        # Should retrain if interval exceeded
        ml_detector.last_trained = datetime.now(timezone.utc) - timedelta(hours=25)
        should_retrain = ml_detector._should_retrain()
        assert should_retrain is True

    @pytest.mark.asyncio
    async def test_anomaly_score_dataclass(self):
        """Test AnomalyScore dataclass."""

        score = AnomalyScore(
            score=0.85,
            is_anomaly=True,
            features={"cost_usd": 1.5, "tokens_in": 2000},
            timestamp=datetime.now(timezone.utc),
        )

        assert score.score == 0.85
        assert score.is_anomaly is True
        assert score.features["cost_usd"] == 1.5


class TestAnomalyDetectorIntegration:
    """Tests for ML integration with existing AnomalyDetector."""

    @pytest.mark.asyncio
    async def test_ml_integration_enabled(self, mock_db_cfg, model_router):
        """Test ML detector integrates with anomaly detector when enabled."""
        from src.father.botops.anomaly import AnomalyDetector
        from src.father.botops.human_queue import HumanQueue

        anomaly_config = {
            "error_rate_threshold": 0.15,
            "cost_spike_threshold_pct": 50,
            "stale_kb_days": 30,
            "booking_conflict_window_hours": 24,
            "ml_enabled": True,
            "ml_config": {
                "enabled": True,
                "model_type": "isolation_forest",
                "contamination": 0.1,
            }
        }

        human_queue = HumanQueue(mock_db_cfg, config={"max_tasks_per_bot": 100})

        anomaly_detector = AnomalyDetector(mock_db_cfg, human_queue, anomaly_config)

        # Should have ML detector initialized
        assert hasattr(anomaly_detector, "ml_detector")
        assert anomaly_detector.ml_detector is not None

    @pytest.mark.asyncio
    async def test_ml_integration_disabled(self, mock_db_cfg, model_router):
        """Test anomaly detector works without ML when disabled."""
        from src.father.botops.anomaly import AnomalyDetector
        from src.father.botops.human_queue import HumanQueue

        anomaly_config = {
            "error_rate_threshold": 0.15,
            "cost_spike_threshold_pct": 50,
            "stale_kb_days": 30,
            "booking_conflict_window_hours": 24,
            "ml_enabled": False,
        }

        human_queue = HumanQueue(mock_db_cfg, config={"max_tasks_per_bot": 100})

        anomaly_detector = AnomalyDetector(mock_db_cfg, human_queue, anomaly_config)

        # Should not have ML detector
        assert not hasattr(anomaly_detector, "ml_detector") or anomaly_detector.ml_detector is None


class TestMLModelPersistence:
    """Tests for ML model persistence."""

    @pytest.mark.asyncio
    async def test_model_save_load(self, ml_detector, mock_db_cfg, tmp_path):
        """Test saving and loading trained model."""
        # Train the model
        now = datetime.now(timezone.utc)
        session = MockAsyncSession()
        cost_logs = []
        for i in range(100):
            created = now - timedelta(hours=i)
            cost_logs.append(create_cost_log_mock(
                bot_id="bot1",
                model="llama-3.1-8b-instant",
                tokens_in=1000,
                tokens_out=500,
                cost_usd=0.001,
                created_at=created
            ))
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = cost_logs
        session.execute = AsyncMock(return_value=mock_result)

        def session_factory():
            return session

        ml_detector._session_factory = session_factory

        await ml_detector.train()

        # Save model
        model_path = tmp_path / "anomaly_model.pkl"
        await ml_detector.save_model(model_path)

        # Create new detector and load model
        new_detector = MLAnomalyDetector(mock_db_cfg, ml_detector.config)
        await new_detector.load_model(model_path)

        assert new_detector.model is not None


class TestAnomalyScore:
    """Tests for AnomalyScore dataclass."""

    def test_anomaly_score_creation(self):
        """Test AnomalyScore dataclass creation."""

        score = AnomalyScore(
            score=0.75,
            is_anomaly=True,
            features={"cost_usd": 10.0, "tokens_in": 50000},
            timestamp=datetime.now(timezone.utc),
        )

        assert score.score == 0.75
        assert score.is_anomaly is True
        assert score.features["cost_usd"] == 10.0

    def test_anomaly_score_normal(self):
        """Test AnomalyScore for normal case."""

        score = AnomalyScore(
            score=0.2,
            is_anomaly=False,
            features={"cost_usd": 0.5, "tokens_in": 1000},
            timestamp=datetime.now(timezone.utc),
        )

        assert score.score == 0.2
        assert score.is_anomaly is False
