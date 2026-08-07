from __future__ import annotations

import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.godfather.db import (
    get_decisions_for_weekly_review,
    get_pending_escalations,
    has_weekly_review_run_this_week,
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
        await save_cost_log(
            db_cfg,
            agent_role="godfather",
            model="gpt-4",
            input_tokens=100,
            output_tokens=50,
            cost=0.01,
            duration_ms=200,
        )

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_weekly_review_uses_datetime_not_string():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = None
    session.execute.return_value = result_mock
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.godfather.db.get_sessionmaker", return_value=sm),
        patch("src.crews.godfather.db.datetime", spec=datetime.datetime) as mock_dt,
    ):
        mock_dt.now.return_value.replace.return_value = datetime.datetime(
            2026, 8, 7, 0, 0, tzinfo=datetime.timezone.utc
        )
        result = await has_weekly_review_run_this_week(db_cfg)

    assert result is False
    assert mock_dt.now.return_value.strftime.call_count == 0
    assert mock_dt.now.return_value.replace.call_count >= 1


@pytest.mark.asyncio
async def test_has_weekly_review_run_this_week_returns_true_when_found():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    mock_log = MagicMock()
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = mock_log
    session.execute.return_value = result_mock
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.db.get_sessionmaker", return_value=sm):
        result = await has_weekly_review_run_this_week(db_cfg)

    assert result is True


@pytest.mark.asyncio
async def test_has_weekly_review_run_this_week_returns_false_when_missing():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = None
    session.execute.return_value = result_mock
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.db.get_sessionmaker", return_value=sm):
        result = await has_weekly_review_run_this_week(db_cfg)

    assert result is False
