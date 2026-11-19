# tests/unit/test_botops_anomaly.py
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.father.botops.anomaly import (
    AnomalyDetector,
    AnomalyType,
)
from src.models.father.human_queue_models import HumanTask, TaskPriority


@pytest.fixture
def mock_db_cfg():
    """Mock database config."""
    return MagicMock()


@pytest.fixture
def mock_human_queue():
    """Mock human queue."""
    queue = AsyncMock()
    created_tasks = []

    async def create_task(**kwargs):
        task = HumanTask(
            id=len(created_tasks) + 1,
            **kwargs
        )
        created_tasks.append(task)
        return task

    queue.create_task = create_task
    queue._created_tasks = created_tasks
    return queue


@pytest.fixture
def anomaly_config():
    return {
        "error_rate_threshold": 0.15,
        "cost_spike_threshold_pct": 50,
        "stale_kb_days": 30,
    }


@pytest.fixture
def anomaly_detector(mock_db_cfg, mock_human_queue, anomaly_config):
    """Create AnomalyDetector with mocked session factory."""
    detector = AnomalyDetector(
        mock_db_cfg,
        mock_human_queue,
        anomaly_config,
        session_factory=lambda: None,  # Use mock sessions
    )
    return detector


class TestAnomalyDetector:
    """Tests for AnomalyDetector."""

    @pytest.mark.asyncio
    async def test_anomaly_detector_creates_high_error_rate_task(self, anomaly_detector, mock_human_queue):
        """Test that anomaly detector creates task for high error rate."""
        anomaly_detector._get_active_bots = AsyncMock(return_value=["test-bot"])

        mock_events = [
            MagicMock(bot_id="test-bot", event_type="fallback", processed=False, created_at=datetime.now(timezone.utc))
            for _ in range(20)
        ] + [
            MagicMock(bot_id="test-bot", event_type="fallback", processed=True, created_at=datetime.now(timezone.utc))
            for _ in range(80)
        ]
        anomaly_detector._get_event_log_data = AsyncMock(return_value=mock_events)

        _ = await anomaly_detector._check_error_rates()

        created = mock_human_queue._created_tasks
        assert len(created) > 0
        task = created[0]
        assert task.source == "anomaly"
        assert "grešaka" in task.title.lower()  # Serbian: "grešaka"
        assert task.priority == TaskPriority.HIGH
        assert task.bot_id == "test-bot"

    @pytest.mark.asyncio
    async def test_anomaly_detector_cost_spike(self, anomaly_detector, mock_human_queue):
        """Test that anomaly detector creates task for cost spike."""
        anomaly_detector._get_cost_data = AsyncMock(return_value={
            "test-bot": {
                "current_cost": 5.0,
                "avg_cost_7d": 1.0,
            }
        })

        _ = await anomaly_detector._check_cost_spikes()

        created = mock_human_queue._created_tasks
        assert len(created) > 0
        task = created[0]
        assert task.source == "anomaly"
        assert "troškova" in task.title.lower()  # Serbian: "troškova"
        assert task.priority == TaskPriority.MEDIUM
        assert task.bot_id == "test-bot"

    @pytest.mark.asyncio
    async def test_anomaly_detector_no_false_positive_low_error_rate(self, anomaly_detector, mock_human_queue):
        """Test that low error rate doesn't create task."""
        anomaly_detector._get_active_bots = AsyncMock(return_value=["test-bot"])

        mock_events = [
            MagicMock(bot_id="test-bot", event_type="fallback", processed=False, created_at=datetime.now(timezone.utc))
            for _ in range(5)
        ] + [
            MagicMock(bot_id="test-bot", event_type="fallback", processed=True, created_at=datetime.now(timezone.utc))
            for _ in range(95)
        ]
        anomaly_detector._get_event_log_data = AsyncMock(return_value=mock_events)

        tasks = await anomaly_detector._check_error_rates()

        assert len(tasks) == 0
        assert len(mock_human_queue._created_tasks) == 0

    @pytest.mark.asyncio
    async def test_anomaly_detector_no_false_positive_normal_cost(self, anomaly_detector, mock_human_queue):
        """Test that normal cost doesn't create task."""
        anomaly_detector._get_cost_data = AsyncMock(return_value={
            "test-bot": {
                "current_cost": 1.1,
                "avg_cost_7d": 1.0,
            }
        })

        tasks = await anomaly_detector._check_cost_spikes()

        assert len(tasks) == 0
        assert len(mock_human_queue._created_tasks) == 0

    @pytest.mark.asyncio
    async def test_anomaly_type_enum(self):
        """Test AnomalyType enum values."""
        assert AnomalyType.HIGH_ERROR_RATE.value == "high_error_rate"
        assert AnomalyType.COST_SPIKE.value == "cost_spike"
        assert AnomalyType.STALE_KB.value == "stale_kb"
        assert AnomalyType.BOOKING_CONFLICT.value == "booking_conflict"
        assert AnomalyType.LOW_KB_COVERAGE.value == "low_kb_coverage"
        assert AnomalyType.CIRCUIT_BREAKER_OPEN.value == "circuit_breaker_open"
