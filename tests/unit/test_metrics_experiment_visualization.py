"""Tests for experiment visualization metric helpers (SI-5 v2-5)."""
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_get_bandit_allocation_history():
    from src.father.selfimprove.metrics import get_bandit_allocation_history

    mock_row1 = MagicMock()
    mock_row1.variant_id = 1
    mock_row1.allocation_probability = 0.5
    mock_row1.created_at = datetime(2026, 9, 1)
    mock_row1.method = "thompson_binary"
    mock_row1.context = {"alpha": 10.0, "beta": 8.0}

    mock_row2 = MagicMock()
    mock_row2.variant_id = 1
    mock_row2.allocation_probability = 0.52
    mock_row2.created_at = datetime(2026, 9, 2)
    mock_row2.method = "thompson_binary"
    mock_row2.context = {"alpha": 11.0, "beta": 7.5}

    mock_row3 = MagicMock()
    mock_row3.variant_id = 2
    mock_row3.allocation_probability = 0.48
    mock_row3.created_at = datetime(2026, 9, 1)
    mock_row3.method = "thompson_binary"
    mock_row3.context = {"alpha": 9.0, "beta": 9.0}

    mock_variant1 = MagicMock()
    mock_variant1.id = 1
    mock_variant1.name = "control"
    mock_variant2 = MagicMock()
    mock_variant2.id = 2
    mock_variant2.name = "treatment"

    # First execute call returns BanditAllocationLog rows, second returns ExperimentVariant rows
    result1 = MagicMock()
    result1.scalars.return_value.all.return_value = [mock_row1, mock_row2, mock_row3]
    result2 = MagicMock()
    result2.scalars.return_value.all.return_value = [mock_variant1, mock_variant2]

    sm = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[result1, result2])
    sm.return_value.__aenter__.return_value = session

    with patch("src.father.selfimprove.metrics_experiment.get_sessionmaker", new=lambda cfg: sm):
        result = await get_bandit_allocation_history(1, None)

    assert "variants" in result
    assert len(result["variants"]) == 2
    assert result["experiment_id"] == 1
    v1 = next(v for v in result["variants"] if v["variant_id"] == 1)
    assert v1["name"] == "control"
    assert len(v1["allocations"]) == 2
    assert v1["allocations"][0]["probability"] == 0.5
    assert v1["allocations"][1]["probability"] == 0.52
    v2 = next(v for v in result["variants"] if v["variant_id"] == 2)
    assert v2["name"] == "treatment"
    assert len(v2["allocations"]) == 1
    assert v2["allocations"][0]["probability"] == 0.48


@pytest.mark.asyncio
async def test_get_sequential_test_history_reconstructs_from_results():
    from src.father.selfimprove.metrics import get_sequential_test_history

    mock_exp = MagicMock()
    mock_exp.id = 1
    mock_exp.sequential_config = {
        "method": "pocock",
        "alpha": 0.05,
        "max_looks": 3
    }

    mock_result1 = MagicMock()
    mock_result1.experiment_id = 1
    mock_result1.variant_id = 1
    mock_result1.window_days = 7
    mock_result1.p_value = 0.03
    mock_result1.created_at = datetime(2026, 9, 1)

    mock_result2 = MagicMock()
    mock_result2.experiment_id = 1
    mock_result2.variant_id = 1
    mock_result2.window_days = 14
    mock_result2.p_value = 0.02
    mock_result2.created_at = datetime(2026, 9, 8)

    mock_result3 = MagicMock()
    mock_result3.experiment_id = 1
    mock_result3.variant_id = 2
    mock_result3.window_days = 7
    mock_result3.p_value = 0.15
    mock_result3.created_at = datetime(2026, 9, 1)

    mock_variant1 = MagicMock()
    mock_variant1.id = 1
    mock_variant1.name = "control"
    mock_variant2 = MagicMock()
    mock_variant2.id = 2
    mock_variant2.name = "treatment"

    # Execute calls: 1) Experiment.get, 2) ExperimentResult query, 3) ExperimentVariant query
    result_exp = MagicMock()
    result_exp.scalar_one_or_none.return_value = mock_exp
    result_results = MagicMock()
    result_results.scalars.return_value.all.return_value = [mock_result1, mock_result2, mock_result3]
    result_variants = MagicMock()
    result_variants.scalars.return_value.all.return_value = [mock_variant1, mock_variant2]

    sm = MagicMock()
    session = AsyncMock()
    session.get = AsyncMock(return_value=mock_exp)
    session.execute = AsyncMock(side_effect=[result_results, result_variants])
    sm.return_value.__aenter__.return_value = session

    with patch("src.father.selfimprove.metrics_experiment.get_sessionmaker", new=lambda cfg: sm):
        result = await get_sequential_test_history(1, None)

    assert "experiment_id" in result
    assert result["experiment_id"] == 1
    assert "looks" in result
    # 2 windows (7, 14) * variants per window = 3 entries (2 for window 7, 1 for window 14)
    assert len(result["looks"]) == 3
    for look in result["looks"]:
        assert "look" in look
        assert "date" in look
        assert "variant_id" in look
        assert "p_value" in look
        assert "upper_bound" in look
        assert "lower_bound" in look
        assert "stopped" in look
        assert "method" in look
        assert "alpha_spent" in look


@pytest.mark.asyncio
async def test_get_guardrail_events_returns_empty_with_note():
    from src.father.selfimprove.metrics import get_guardrail_events

    sm = MagicMock()
    session = AsyncMock()
    sm.return_value.__aenter__.return_value = session

    with patch("src.father.selfimprove.metrics_experiment.get_sessionmaker", new=lambda cfg: sm):
        result = await get_guardrail_events(1, None)

    assert result["experiment_id"] == 1
    assert result["events"] == []
    assert "note" in result
    assert "not currently persisted" in result["note"].lower()


@pytest.mark.asyncio
async def test_get_cross_template_results_delegates():
    from src.father.selfimprove.metrics import get_cross_template_results

    with patch("src.father.selfimprove.cross_template_analysis.aggregate_results_cross_template", new=AsyncMock(return_value={"source_template": {}, "target_templates": {}, "cross_template": {}})) as mock_agg:
        result = await get_cross_template_results(1, None)
        assert "source_template" in result
        assert "target_templates" in result
        assert "cross_template" in result
        mock_agg.assert_awaited_once()
    # Check that it was called with exp_id=1, window_days=7, and some db_cfg
    args, kwargs = mock_agg.await_args
    assert args[0] == 1
    assert kwargs.get("window_days") == 7 or args[1] == 7


@pytest.mark.asyncio
async def test_get_sequential_test_history_no_experiment():
    from src.father.selfimprove.metrics import get_sequential_test_history

    sm = MagicMock()
    session = AsyncMock()
    session.get = AsyncMock(return_value=None)
    sm.return_value.__aenter__.return_value = session

    with patch("src.father.selfimprove.metrics_experiment.get_sessionmaker", new=lambda cfg: sm):
        result = await get_sequential_test_history(999, None)

    assert result["experiment_id"] == 999
    assert result["looks"] == []


@pytest.mark.asyncio
async def test_get_bandit_allocation_history_empty():
    from src.father.selfimprove.metrics import get_bandit_allocation_history

    result1 = MagicMock()
    result1.scalars.return_value.all.return_value = []
    result2 = MagicMock()
    result2.scalars.return_value.all.return_value = []

    sm = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[result1, result2])
    sm.return_value.__aenter__.return_value = session

    with patch("src.father.selfimprove.metrics_experiment.get_sessionmaker", new=lambda cfg: sm):
        result = await get_bandit_allocation_history(1, None)

    assert result["experiment_id"] == 1
    assert result["variants"] == []
