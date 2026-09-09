"""Tests for cron registration in scheduler."""
from unittest.mock import MagicMock, patch

from src.father.scheduler import setup_scheduler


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
