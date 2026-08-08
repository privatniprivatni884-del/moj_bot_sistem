from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.father.supervisor import (
    SUPERVISOR_PERIODS,
    _previous_weekly_totals,
    _run_crew,
    _run_period,
    _seed_last_run,
    supervisor_loop,
)


def test_supervisor_periods_registry():
    assert set(SUPERVISOR_PERIODS) == {"daily", "weekly", "monthly"}
    assert SUPERVISOR_PERIODS["daily"]["interval"] == 86400
    assert SUPERVISOR_PERIODS["weekly"]["interval"] == 604800
    assert SUPERVISOR_PERIODS["monthly"]["interval"] == 2592000
    assert all(
        "aggregate" in spec and "rules" in spec for spec in SUPERVISOR_PERIODS.values()
    )


def _stats(**overrides) -> dict:
    base = {
        "total_bots": 2,
        "total_appointments": 5,
        "total_insights": 1,
        "total_escalations": 0,
        "silent_bots": 0,
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_run_period_daily_writes_report_and_saves():
    db_cfg = MagicMock(spec=DatabaseConfig)
    stats = _stats()
    items = [
        {"action": "info", "severity": "info", "message": "Dnevni izveštaj"},
        {"action": "alert", "severity": "warning", "message": "Eskalacije"},
    ]
    critical = [
        {
            "action": "escalate",
            "severity": "critical",
            "message": "Botovi ne šalju izveštaje.",
        }
    ]

    with (
        patch.dict(
            SUPERVISOR_PERIODS["daily"],
            {
                "aggregate": AsyncMock(return_value=stats),
                "rules": MagicMock(return_value=(items, critical)),
            },
        ),
        patch(
            "src.crews.father.supervisor.save_supervisor_report",
            AsyncMock(return_value=1),
        ) as ssr,
        patch("src.crews.father.supervisor.save_escalation", AsyncMock()) as se,
        patch("src.crews.father.supervisor.save_insight_dedupe", AsyncMock()) as si,
        patch("src.crews.father.supervisor.father_ai_enabled", return_value=False),
    ):
        await _run_period(db_cfg, "daily")

    ssr.assert_awaited_once()
    se.assert_awaited_once()
    assert si.await_count == 2
    req = se.await_args.args[1]
    assert req.source_bot_id == "supervisor"
    assert req.severity == "critical"
    assert req.details == {"period": "daily"}
    first_insight = si.await_args_list[0].args[2]
    assert first_insight.action == "nothing"
    assert first_insight.message == "Dnevni izveštaj"


@pytest.mark.asyncio
async def test_run_period_weekly_uses_previous_totals():
    db_cfg = MagicMock(spec=DatabaseConfig)
    stats = _stats(total_appointments=100)

    with (
        patch.dict(
            SUPERVISOR_PERIODS["weekly"],
            {"aggregate": AsyncMock(return_value=stats)},
        ),
        patch(
            "src.crews.father.supervisor._previous_weekly_totals",
            AsyncMock(return_value={"total_appointments": 10}),
        ),
        patch(
            "src.crews.father.supervisor.build_weekly_trends",
            return_value=([], []),
        ) as bwt,
        patch(
            "src.crews.father.supervisor.save_supervisor_report",
            AsyncMock(return_value=1),
        ),
        patch("src.crews.father.supervisor.father_ai_enabled", return_value=False),
    ):
        await _run_period(db_cfg, "weekly")

    bwt.assert_called_once_with(stats, {"total_appointments": 10})


@pytest.mark.asyncio
async def test_run_period_invokes_crew_when_ai_enabled():
    db_cfg = MagicMock(spec=DatabaseConfig)
    stats = _stats()

    with (
        patch.dict(
            SUPERVISOR_PERIODS["daily"],
            {
                "aggregate": AsyncMock(return_value=stats),
                "rules": MagicMock(return_value=([], [])),
            },
        ),
        patch(
            "src.crews.father.supervisor.save_supervisor_report",
            AsyncMock(return_value=1),
        ),
        patch("src.crews.father.supervisor.father_ai_enabled", return_value=True),
        patch("src.crews.father.supervisor._run_crew", AsyncMock()) as rc,
    ):
        await _run_period(db_cfg, "daily")

    rc.assert_awaited_once_with(db_cfg, "daily", stats)


def _mock_weekly_session(row):
    scalars = MagicMock()
    scalars.first.return_value = row
    result = MagicMock()
    result.scalars.return_value = scalars
    session = AsyncMock()
    session.execute.return_value = result
    session.__aenter__.return_value = session
    return MagicMock(return_value=session)


@pytest.mark.asyncio
async def test_previous_weekly_totals_with_row():
    db_cfg = MagicMock(spec=DatabaseConfig)
    row = MagicMock()
    row.total_appointments = 42

    with patch(
        "src.crews.father.supervisor.get_sessionmaker",
        return_value=_mock_weekly_session(row),
    ):
        got = await _previous_weekly_totals(db_cfg)

    assert got == {"total_appointments": 42}


@pytest.mark.asyncio
async def test_previous_weekly_totals_without_row():
    db_cfg = MagicMock(spec=DatabaseConfig)

    with patch(
        "src.crews.father.supervisor.get_sessionmaker",
        return_value=_mock_weekly_session(None),
    ):
        got = await _previous_weekly_totals(db_cfg)

    assert got == {"total_appointments": 0}


@pytest.mark.asyncio
async def test_run_crew_swallows_import_error():
    db_cfg = MagicMock(spec=DatabaseConfig)
    with (
        patch.dict("sys.modules", {"src.crews.father.crew_supervisor": None}),
        patch("src.crews.father.supervisor.logger.exception") as exc,
    ):
        await _run_crew(db_cfg, "daily", {})

    exc.assert_called_once()
    assert exc.call_args.args == ("Crew supervisor failed for period %s", "daily")


@pytest.mark.asyncio
async def test_seed_last_run_returns_latest_per_period():
    db_cfg = MagicMock(spec=DatabaseConfig)
    created = datetime(2026, 8, 1, tzinfo=timezone.utc)
    rows = [("daily", created), ("weekly", created)]

    with patch(
        "src.crews.father.supervisor.get_sessionmaker",
        return_value=_mock_reports_session(rows),
    ):
        got = await _seed_last_run(db_cfg)

    assert got == {"daily": created, "weekly": created}


def _mock_reports_session(rows):
    result = MagicMock()
    result.all.return_value = rows
    session = AsyncMock()
    session.execute.return_value = result
    session.__aenter__.return_value = session
    return MagicMock(return_value=session)


def _fake_sleep_sequence(outcomes):
    seq = list(outcomes)

    async def fake_sleep(_delay):
        outcome = seq.pop(0)
        if outcome is not None:
            raise outcome

    return fake_sleep


@pytest.mark.asyncio
async def test_supervisor_loop_runs_due_periods():
    db_cfg = MagicMock(spec=DatabaseConfig)
    fake_sleep = _fake_sleep_sequence([None, None, asyncio.CancelledError()])

    with (
        patch("src.crews.father.supervisor.asyncio.sleep", fake_sleep),
        patch(
            "src.crews.father.supervisor._seed_last_run",
            AsyncMock(return_value={}),
        ),
        patch("src.crews.father.supervisor._run_period", AsyncMock()) as rp,
    ):
        await supervisor_loop({"db_cfg": db_cfg})

    assert rp.await_count == 3


@pytest.mark.asyncio
async def test_supervisor_loop_skips_without_db_cfg():
    fake_sleep = _fake_sleep_sequence([None, None, asyncio.CancelledError()])

    with (
        patch("src.crews.father.supervisor.asyncio.sleep", fake_sleep),
        patch("src.crews.father.supervisor._run_period", AsyncMock()) as rp,
    ):
        await supervisor_loop({})

    rp.assert_not_called()


@pytest.mark.asyncio
async def test_supervisor_loop_seeded_periods_not_rerun():
    db_cfg = MagicMock(spec=DatabaseConfig)
    now = datetime.now(timezone.utc)
    fake_sleep = _fake_sleep_sequence([None, None, asyncio.CancelledError()])

    with (
        patch("src.crews.father.supervisor.asyncio.sleep", fake_sleep),
        patch(
            "src.crews.father.supervisor._seed_last_run",
            AsyncMock(return_value={"daily": now, "weekly": now, "monthly": now}),
        ),
        patch("src.crews.father.supervisor._run_period", AsyncMock()) as rp,
    ):
        await supervisor_loop({"db_cfg": db_cfg})

    rp.assert_not_called()
