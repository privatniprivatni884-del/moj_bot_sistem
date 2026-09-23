"""Scheduler utilities for father bot."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from datetime import datetime, timedelta, timezone

from src.father.observability.pushgateway import push_job_metrics
from src.father.selfimprove.bandit_scheduler import (
    cron_bandit_cleanup,
    cron_bandit_persist,
)
from src.father.selfimprove.cross_template_scheduler import (
    cron_bridge_guardrails,
    cron_cross_template_version_check,
)

logger = logging.getLogger(__name__)


async def _run_with_metrics(job_name: str, coro_factory) -> None:
    start = time.perf_counter()
    ok = True
    try:
        await coro_factory()
    except Exception:
        ok = False
        raise
    finally:
        await push_job_metrics(job_name, ok, time.perf_counter() - start)


async def run_daily_at(time_str: str, coro_factory) -> None:
    """Run a coroutine daily at the specified UTC time (HH:MM format)."""
    hour, minute = map(int, time_str.split(":"))

    while True:
        now = datetime.now(timezone.utc)
        next_run = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if next_run <= now:
            next_run += timedelta(days=1)

        wait_seconds = (next_run - now).total_seconds()
        logger.info("Next run at %s (in %.0f seconds)", next_run.isoformat(), wait_seconds)

        try:
            await asyncio.sleep(wait_seconds)
        except asyncio.CancelledError:
            break

        try:
            await coro_factory()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Scheduled job failed")


async def run_every_minutes(minutes: int, coro_factory) -> None:
    """Run coro_factory() every `minutes` minutes (first run after interval)."""
    if minutes <= 0:
        raise ValueError("minutes must be positive")
    try:
        while True:
            await asyncio.sleep(minutes * 60)
            try:
                await coro_factory()
            except Exception:
                logger.exception(f"run_every_minutes({minutes}) job failed")
    except asyncio.CancelledError:
        pass


async def run_hourly(coro_factory) -> None:
    """Run coro_factory() every hour on the hour."""
    try:
        while True:
            now = datetime.now(timezone.utc)
            next_hour = (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
            await asyncio.sleep((next_hour - now).total_seconds())
            try:
                await coro_factory()
            except Exception:
                logger.exception("run_hourly job failed")
    except asyncio.CancelledError:
        pass


async def run_monthly_at(day: int, time_str: str, coro_factory) -> None:
    """Run coro_factory() on `day` of each month at `time_str` UTC."""
    hour, minute = map(int, time_str.split(":"))
    while True:
        now = datetime.now(timezone.utc)
        try:
            next_run = now.replace(day=day, hour=hour, minute=minute, second=0, microsecond=0)
        except ValueError:
            next_run = now.replace(day=28, hour=hour, minute=minute, second=0, microsecond=0)
        if next_run <= now:
            year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
            try:
                next_run = next_run.replace(year=year, month=month)
            except ValueError:
                next_run = next_run.replace(year=year, month=month, day=28)
        wait_seconds = (next_run - now).total_seconds()
        logger.info("Monthly run at %s (in %.0f seconds)", next_run.isoformat(), wait_seconds)
        try:
            await asyncio.sleep(wait_seconds)
        except asyncio.CancelledError:
            break
        try:
            await coro_factory()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Monthly job failed")


def setup_scheduler(app):
    """Register scheduled jobs."""
    # Proactive KB cron - daily at 03:00 UTC
    if app.get("proactive_kb_enabled", True):
        from src.father.routes.cron_proactive_kb import cron_proactive_kb

        asyncio.create_task(run_daily_at("03:00", lambda: _run_with_metrics("proactive_kb", lambda: cron_proactive_kb(app))))

    # Cohort re-evaluation cron - daily at 03:30 UTC
    if app.get("cohort_enabled", False):
        from src.father.selfimprove.cohort_scheduler import cron_cohort_reeval

        asyncio.create_task(run_daily_at("03:30", lambda: _run_with_metrics("cohort_reeval", lambda: cron_cohort_reeval(app))))

    # Cross-bot mining cron - daily at 04:00 UTC
    if app.get("cross_bot_enabled", False):
        from src.father.routes.cron_cross_bot import cron_cross_bot

        asyncio.create_task(run_daily_at("04:00", lambda: cron_cross_bot(app)))

    # Cohort health metrics cron - daily at 04:30 UTC
    if app.get("cohort_enabled", False):
        from src.father.selfimprove.cohort_scheduler import cron_cohort_health

        asyncio.create_task(run_daily_at("04:30", lambda: cron_cohort_health(app)))

    # Experiment A/B test cron - daily at 05:00 UTC
    if app.get("experiment_abtest_enabled", False):
        from src.father.selfimprove.experiment_scheduler import abtest_cron

        asyncio.create_task(run_daily_at("05:00", lambda: abtest_cron(app)))

    # SI-7 LLM Analyst cron - daily at 06:00 UTC
    if app.get("si7_analyst_enabled", False):
        from scripts.si7_analyst import run_analyst_once

        asyncio.create_task(run_daily_at("06:00", lambda: run_analyst_once(app["db_cfg"])))

    # Cross-template bridge guardrails cron - every 5 minutes
    if app.get("cross_template_enabled", False):
        asyncio.create_task(run_every_minutes(5, lambda: cron_bridge_guardrails(app)))

    # Cross-template version check cron - hourly
    if app.get("cross_template_enabled", False):
        asyncio.create_task(run_hourly(lambda: cron_cross_template_version_check(app)))

    # Auto-rollback cron - hourly (configurable via AUTO_ROLLBACK_INTERVAL_HOURS)
    if app.get("experiment_abtest_enabled", False):
        from src.father.selfimprove.experiment_scheduler import run_auto_rollback_cron

        interval_hours = int(os.getenv("AUTO_ROLLBACK_INTERVAL_HOURS", "1"))
        if interval_hours <= 0:
            interval_hours = 1
        asyncio.create_task(run_every_minutes(interval_hours * 60, lambda: _run_with_metrics("auto_rollback", lambda: run_auto_rollback_cron(app))))

    # Bandit persistence cron - every 5 minutes
    if app.get("bandit_enabled", False):
        asyncio.create_task(run_every_minutes(5, lambda: _run_with_metrics("bandit_persist", lambda: cron_bandit_persist(app))))

    # Bandit cleanup cron - daily at 03:00 UTC
    if app.get("bandit_enabled", False):
        asyncio.create_task(run_daily_at("03:00", lambda: _run_with_metrics("bandit_cleanup", lambda: cron_bandit_cleanup(app))))

    # KB staleness check - monthly 1st at 04:00 UTC
    if app.get("kb_staleness_enabled", False):
        from src.father.routes import cron_kb_staleness

        asyncio.create_task(run_monthly_at(1, "04:00", lambda: cron_kb_staleness(app)))

    # KB review expiry - daily 06:00 UTC (travels with digest flag)
    if app.get("kb_digest_enabled", False):
        from src.father.routes import cron_kb_review_expiry

        asyncio.create_task(run_daily_at("06:00", lambda: _run_with_metrics("kb_review_expiry", lambda: cron_kb_review_expiry(app))))

