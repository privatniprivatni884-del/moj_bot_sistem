# tests/unit/test_cross_bot_experiment_api.py
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.models.father import CrossBotExperiment


@pytest.mark.asyncio
async def test_list_cross_bot_experiments():
    from src.father.selfimprove.crossbot_experiment_api import list_cross_bot_experiments
    mock_session = AsyncMock()
    exp_row = MagicMock()
    exp_row.id = 1
    exp_row.name = "cb-exp"
    exp_row.template = "tpl_a"
    exp_row.description = "desc"
    exp_row.status = "running"
    exp_row.source_experiment_id = 5
    exp_row.bridge_id = 2
    exp_row.started_at = None
    exp_row.ended_at = None
    exp_row.variant_config = {}
    exp_row.traffic_allocation = {}

    # Mock: session.execute() returns an awaitable that yields an object with scalars() method
    mock_result = MagicMock()
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [exp_row]
    mock_result.scalars.return_value = mock_scalars
    mock_session.execute = AsyncMock(return_value=mock_result)

    result = await list_cross_bot_experiments(mock_session)
    assert isinstance(result, list)
    assert result[0]["name"] == "cb-exp"
    assert result[0]["source_experiment_id"] == 5


@pytest.mark.asyncio
async def test_create_cross_bot_experiment():
    from src.father.selfimprove.crossbot_experiment_api import create_cross_bot_experiment
    mock_session = AsyncMock()
    exp = await create_cross_bot_experiment(
        mock_session, "cb-exp", "tpl_a", source_experiment_id=5, bridge_id=2
    )
    assert isinstance(exp, CrossBotExperiment)
    assert exp.source_experiment_id == 5
    assert exp.bridge_id == 2
    mock_session.add.assert_called_once()
