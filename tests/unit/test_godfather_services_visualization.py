from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, timezone


@pytest.fixture
def cfg():
    return MagicMock()


@pytest.fixture
def mock_db():
    res = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(return_value=res)
    session.commit = AsyncMock()
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock(return_value=cm)
    with patch("src.godfather.services.get_sessionmaker", return_value=sm):
        yield sm, cm, session, res


class TestGetBanditVisualization:
    async def test_calls_metrics_and_returns_dict(self, mock_db, cfg):
        from src.godfather.services import get_bandit_visualization

        with patch("src.godfather.services.get_bandit_allocation_history", new=AsyncMock(return_value={"experiment_id": 1, "variants": []})) as mock_metrics:
            result = await get_bandit_visualization("bot1", 1, cfg)
            assert result == {"experiment_id": 1, "variants": []}
            mock_metrics.assert_awaited_once_with(1, cfg)


class TestGetSequentialVisualization:
    async def test_calls_metrics_and_returns_dict(self, mock_db, cfg):
        from src.godfather.services import get_sequential_visualization

        with patch("src.godfather.services.get_sequential_test_history", new=AsyncMock(return_value={"experiment_id": 1, "looks": []})) as mock_metrics:
            result = await get_sequential_visualization("bot1", 1, cfg)
            assert result == {"experiment_id": 1, "looks": []}
            mock_metrics.assert_awaited_once_with(1, cfg)


class TestGetGuardrailHistory:
    async def test_calls_metrics_and_returns_dict(self, mock_db, cfg):
        from src.godfather.services import get_guardrail_history

        with patch("src.godfather.services.get_guardrail_events", new=AsyncMock(return_value={"experiment_id": 1, "events": []})) as mock_metrics:
            result = await get_guardrail_history("bot1", 1, cfg)
            assert result == {"experiment_id": 1, "events": []}
            mock_metrics.assert_awaited_once_with(1, cfg)


class TestGetCrossTemplateResults:
    async def test_calls_metrics_and_returns_dict(self, mock_db, cfg):
        from src.godfather.services import get_cross_template_results

        # Patch the internal function that get_cross_template_results calls
        with patch("src.godfather.services.get_cross_template_results_metrics", new=AsyncMock(return_value={"source_template": {}, "target_templates": {}})) as mock_metrics:
            result = await get_cross_template_results("bot1", 1, cfg)
            assert result == {"source_template": {}, "target_templates": {}}
            mock_metrics.assert_awaited_once_with(1, cfg)
