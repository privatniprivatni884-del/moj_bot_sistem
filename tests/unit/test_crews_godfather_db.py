from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.godfather.db import (
    get_decisions_for_weekly_review,
    get_pending_escalations,
    save_cost_log,
    update_decision_status,
)


@pytest.mark.asyncio
async def test_get_pending_escalations():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []
    session.execute.return_value = mock_result
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.db.get_sessionmaker", return_value=sm):
        result = await get_pending_escalations(db_cfg)

    assert isinstance(result, list)


@pytest.mark.asyncio
async def test_update_decision_status():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.godfather.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.log_decision_event", new_callable=AsyncMock),
    ):
        await update_decision_status(db_cfg, 1, "approved", "godfather")

    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_decisions_for_weekly_review():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []
    session.execute.return_value = mock_result
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.db.get_sessionmaker", return_value=sm):
        result = await get_decisions_for_weekly_review(db_cfg)

    assert isinstance(result, list)


@pytest.mark.asyncio
async def test_save_cost_log():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.add.return_value = None
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.db.get_sessionmaker", return_value=sm):
        rid = await save_cost_log(
            db_cfg, agent_role="godfather", model="gpt-4",
            input_tokens=100, output_tokens=50, cost=0.01, duration_ms=200,
        )

    session.add.assert_called_once()
    session.commit.assert_awaited_once()
