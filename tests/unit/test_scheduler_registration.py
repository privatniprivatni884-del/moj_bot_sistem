"""Tests for cron registration in scheduler."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from src.father.scheduler import run_monthly_at, setup_scheduler


class _FakeNow(datetime):
    """mid-March 2026; day=1 of March already passed"""

    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 3, 15, 10, 0, 0, tzinfo=tz or timezone.utc)


def test_cross_template_jobs_registered_when_enabled():
    """Cross-template crons are scheduled when cross_template_enabled is True."""
    app = MagicMock()
    app.get.side_effect = lambda key, default=False: {
        "cross_template_enabled": True,
        "cohort_enabled": False,
        "proactive_kb_enabled": False,
        "cross_bot_enabled": False,
        "experiment_abtest_enabled": False,
        "si7_analyst_enabled": False,
    }.get(key, default)

    created_tasks = []

    def capture_create_task(coro):
        created_tasks.append(coro)
        return MagicMock()

    with patch("src.father.scheduler.asyncio.create_task", side_effect=capture_create_task):
        setup_scheduler(app)

    # Verify cross-template crons were scheduled
    # run_every_minutes(5, lambda: cron_bridge_guardrails(app))
    # run_hourly(lambda: cron_cross_template_version_check(app))
    assert len(created_tasks) == 2

    # Check that both tasks are the cross-template ones by inspecting the coroutines
    # The coroutines should be the run_every_minutes and run_hourly wrappers
    task_names = [coro.cr_code.co_name for coro in created_tasks]
    assert "run_every_minutes" in task_names
    assert "run_hourly" in task_names


def test_cross_template_jobs_not_registered_when_disabled():
    """Cross-template crons are NOT scheduled when cross_template_enabled is False."""
    app = MagicMock()
    app.get.return_value = False

    created_tasks = []

    def capture_create_task(coro):
        created_tasks.append(coro)
        return MagicMock()

    with patch("src.father.scheduler.asyncio.create_task", side_effect=capture_create_task):
        setup_scheduler(app)

    # No cross-template tasks should be created
    # Other features are also disabled, so no tasks at all
    assert len(created_tasks) == 0


def test_bandit_jobs_registered_when_enabled():
    """Bandit crons are scheduled when bandit_enabled is True."""
    app = MagicMock()
    app.get.side_effect = lambda key, default=False: {
        "bandit_enabled": True,
        "cross_template_enabled": False,
        "cohort_enabled": False,
        "proactive_kb_enabled": False,
        "cross_bot_enabled": False,
        "experiment_abtest_enabled": False,
        "si7_analyst_enabled": False,
    }.get(key, default)

    created_tasks = []

    def capture_create_task(coro):
        created_tasks.append(coro)
        return MagicMock()

    with patch("src.father.scheduler.asyncio.create_task", side_effect=capture_create_task):
        setup_scheduler(app)

    # Verify bandit crons were scheduled
    # run_every_minutes(5, lambda: cron_bandit_persist(app))
    # run_daily_at("03:00", lambda: cron_bandit_cleanup(app))
    assert len(created_tasks) == 2

    # Check that both tasks are the bandit ones by inspecting the coroutines
    task_names = [coro.cr_code.co_name for coro in created_tasks]
    assert "run_every_minutes" in task_names
    assert "run_daily_at" in task_names


def test_bandit_jobs_not_registered_when_disabled():
    """Bandit crons are NOT scheduled when bandit_enabled is False."""
    app = MagicMock()
    app.get.side_effect = lambda key, default=False: {
        "bandit_enabled": False,
        "cross_template_enabled": False,
        "cohort_enabled": False,
        "proactive_kb_enabled": False,
        "cross_bot_enabled": False,
        "experiment_abtest_enabled": False,
        "si7_analyst_enabled": False,
    }.get(key, default)

    created_tasks = []

    def capture_create_task(coro):
        created_tasks.append(coro)
        return MagicMock()

    with patch("src.father.scheduler.asyncio.create_task", side_effect=capture_create_task):
        setup_scheduler(app)

    # No bandit tasks should be created
    # Other features are also disabled, so no tasks at all
    assert len(created_tasks) == 0


async def test_run_monthly_at_targets_next_month_when_day_passed(monkeypatch):
    calls = []
    sleeps = []

    async def _job():
        calls.append(1)

    def _fake_sleep(seconds):
        sleeps.append(seconds)
        raise RuntimeError("stop-loop")  # propagates: impl catches CancelledError, not Exception

    monkeypatch.setattr("src.father.scheduler.datetime", _FakeNow)
    monkeypatch.setattr("src.father.scheduler.asyncio.sleep", _fake_sleep)

    with pytest.raises(RuntimeError, match="stop-loop"):
        await run_monthly_at(1, "04:00", _job)

    assert calls == []  # March 1 04:00 already passed -> no run this month
    target = datetime(2026, 4, 1, 4, 0, 0, tzinfo=timezone.utc)
    assert sleeps == [pytest.approx((target - _FakeNow.now()).total_seconds(), abs=1)]


async def test_run_monthly_at_cancelled_breaks_cleanly(monkeypatch):
    """CancelledError during sleep is swallowed -> loop exits, job not run."""
    calls = []

    async def _job():
        calls.append(1)

    def _fake_sleep(_seconds):
        raise asyncio.CancelledError

    monkeypatch.setattr("src.father.scheduler.datetime", _FakeNow)
    monkeypatch.setattr("src.father.scheduler.asyncio.sleep", _fake_sleep)

    await run_monthly_at(1, "04:00", _job)  # returns normally
    assert calls == []


def test_kb_staleness_and_review_expiry_registered_when_enabled():
    """KB staleness + review-expiry crons are scheduled when enabled."""
    app = MagicMock()
    app.get.side_effect = lambda key, default=False: {
        "kb_staleness_enabled": True,
        "kb_digest_enabled": True,
        "bandit_enabled": False,
        "cross_template_enabled": False,
        "cohort_enabled": False,
        "proactive_kb_enabled": False,
        "cross_bot_enabled": False,
        "experiment_abtest_enabled": False,
        "si7_analyst_enabled": False,
    }.get(key, default)

    created_tasks = []

    def capture_create_task(coro):
        created_tasks.append(coro)
        return MagicMock()

    with patch("src.father.scheduler.asyncio.create_task", side_effect=capture_create_task):
        setup_scheduler(app)

    assert len(created_tasks) == 2

    task_names = [coro.cr_code.co_name for coro in created_tasks]
    assert "run_monthly_at" in task_names
    assert "run_daily_at" in task_names


def test_kb_crons_not_registered_when_disabled():
    """KB staleness/review-expiry crons are NOT scheduled when disabled."""
    app = MagicMock()
    app.get.side_effect = lambda key, default=False: {
        "kb_staleness_enabled": False,
        "kb_digest_enabled": False,
        "bandit_enabled": False,
        "cross_template_enabled": False,
        "cohort_enabled": False,
        "proactive_kb_enabled": False,
        "cross_bot_enabled": False,
        "experiment_abtest_enabled": False,
        "si7_analyst_enabled": False,
    }.get(key, default)

    created_tasks = []

    def capture_create_task(coro):
        created_tasks.append(coro)
        return MagicMock()

    with patch("src.father.scheduler.asyncio.create_task", side_effect=capture_create_task):
        setup_scheduler(app)

    assert len(created_tasks) == 0
