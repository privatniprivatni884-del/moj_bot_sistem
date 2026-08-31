from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.godfather.cost_tracker import CostTracker
from src.models.father import AiCostLog


@pytest.mark.asyncio
async def test_log_call():
    db_cfg = MagicMock(spec=DatabaseConfig)
    tracker = CostTracker(db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        await tracker.log_call("Strateg", "llama3-70b", 100, 50, 0.0001, 200, True)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_log_call_persists_bot_id():
    db_cfg = MagicMock(spec=DatabaseConfig)
    tracker = CostTracker(db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        await tracker.log_call(
            agent_role="strategist",
            model="gpt-test",
            input_tokens=10,
            output_tokens=5,
            cost=0.001,
            duration_ms=0,
            bot_id="BOT-123",
        )

    session.add.assert_called_once()
    added_record = session.add.call_args[0][0]
    assert isinstance(added_record, AiCostLog)
    assert added_record.bot_id == "BOT-123"
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_daily_total():
    db_cfg = MagicMock(spec=DatabaseConfig)
    tracker = CostTracker(db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.return_value = 0.05
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        total = await tracker.daily_total()

    assert total == 0.05
