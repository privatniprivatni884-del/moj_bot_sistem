from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.selfimprove.scheduler import daily_outcome_job


@pytest.mark.asyncio
async def test_daily_outcome_job_threads_db_cfg_to_inner_calls():
    db_cfg = MagicMock()
    decision = SimpleNamespace(id=42)

    with (
        patch(
            "src.father.selfimprove.scheduler.get_decisions_ready_for_measurement",
            AsyncMock(return_value=[decision]),
        ) as get_ready,
        patch(
            "src.father.selfimprove.scheduler.get_windows",
            return_value=[7],
        ),
        patch(
            "src.father.selfimprove.scheduler.measure_outcome",
            AsyncMock(return_value=object()),
        ) as measure,
        patch(
            "src.father.selfimprove.scheduler.check_negative_outcomes",
            AsyncMock(return_value=[]),
        ) as check_alerts,
        patch(
            "src.father.selfimprove.scheduler.try_auto_rollback",
            AsyncMock(),
        ) as rollback,
    ):
        summary = await daily_outcome_job(db_cfg=db_cfg)

    get_ready.assert_awaited_once_with(7, db_cfg=db_cfg)
    measure.assert_awaited_once_with(42, 7, db_cfg=db_cfg)
    check_alerts.assert_awaited_once_with(db_cfg=db_cfg)
    rollback.assert_not_awaited()
    assert summary["measured"] == 1


@pytest.mark.asyncio
async def test_daily_outcome_job_rolls_back_negative_alerts_with_db_cfg():
    db_cfg = MagicMock()

    with (
        patch(
            "src.father.selfimprove.scheduler.get_decisions_ready_for_measurement",
            AsyncMock(return_value=[]),
        ),
        patch(
            "src.father.selfimprove.scheduler.get_windows",
            return_value=[],
        ),
        patch(
            "src.father.selfimprove.scheduler.check_negative_outcomes",
            AsyncMock(return_value=[{"decision_id": 7}]),
        ) as check_alerts,
        patch(
            "src.father.selfimprove.scheduler.try_auto_rollback",
            AsyncMock(),
        ) as rollback,
    ):
        await daily_outcome_job(db_cfg=db_cfg)

    check_alerts.assert_awaited_once_with(db_cfg=db_cfg)
    rollback.assert_awaited_once_with(7, db_cfg=db_cfg)


class TestDailyOutcomeLoop:
    async def _run_loop(self, hour: int, expect_called: bool):
        from src.bot.father import _daily_outcome_loop

        db_cfg = MagicMock()
        app_mock = {"db_cfg": db_cfg}
        real_dt = datetime
        real_sleep = asyncio.sleep
        sleep_count = 0

        async def sleep_controlled(delay):
            nonlocal sleep_count
            sleep_count += 1
            if sleep_count >= 2:
                raise asyncio.CancelledError()
            await real_sleep(0)

        with (
            patch("src.bot.father.asyncio.sleep", sleep_controlled),
            patch("src.bot.father.datetime") as mock_dt,
            patch("src.bot.father.daily_outcome_job", new=AsyncMock()) as job,
            patch("src.bot.father.DAILY_OUTCOME_CHECK_INTERVAL", 0.01),
        ):
            mock_dt.now.return_value = real_dt(
                2026, 8, 28, hour, 0, tzinfo=timezone.utc
            )
            task = asyncio.create_task(_daily_outcome_loop(app_mock))
            await asyncio.wait([task])

        if expect_called:
            job.assert_awaited_once_with(db_cfg=db_cfg)
        else:
            job.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_runs_job_at_utc_hour_2(self):
        await self._run_loop(hour=2, expect_called=True)

    @pytest.mark.asyncio
    async def test_skips_job_outside_utc_hour_2(self):
        await self._run_loop(hour=1, expect_called=False)

    @pytest.mark.asyncio
    async def test_skips_without_db_cfg(self):
        from src.bot.father import _daily_outcome_loop

        real_dt = datetime
        real_sleep = asyncio.sleep
        sleep_count = 0

        async def sleep_controlled(delay):
            nonlocal sleep_count
            sleep_count += 1
            if sleep_count >= 2:
                raise asyncio.CancelledError()
            await real_sleep(0)

        with (
            patch("src.bot.father.asyncio.sleep", sleep_controlled),
            patch("src.bot.father.datetime") as mock_dt,
            patch("src.bot.father.daily_outcome_job", new=AsyncMock()) as job,
            patch("src.bot.father.DAILY_OUTCOME_CHECK_INTERVAL", 0.01),
        ):
            mock_dt.now.return_value = real_dt(
                2026, 8, 28, 2, 0, tzinfo=timezone.utc
            )
            task = asyncio.create_task(_daily_outcome_loop({}))
            await asyncio.wait([task])

        job.assert_not_awaited()
