from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.crews.father.config import father_ai_enabled
from src.crews.father.db import (
    aggregate_daily,
    aggregate_monthly,
    aggregate_weekly,
    save_escalation,
    save_insight_dedupe,
    save_supervisor_report,
)
from src.crews.father.rules import (
    build_daily_items,
    build_monthly_proposals,
    build_weekly_trends,
)
from src.crews.models import EscalationRequest, MentorInsight
from src.database import get_sessionmaker
from src.models.father import SupervisorReport

logger = logging.getLogger(__name__)

SUPERVISOR_BOT_ID = "supervisor"
SUPERVISOR_CHECK_INTERVAL = 3600

_INSIGHT_ACTIONS = ("ask_owner", "alert", "escalate", "nothing")

SUPERVISOR_PERIODS = {
    "daily": {
        "interval": 86400,
        "aggregate": aggregate_daily,
        "rules": build_daily_items,
    },
    "weekly": {
        "interval": 604800,
        "aggregate": aggregate_weekly,
        "rules": build_weekly_trends,
    },
    "monthly": {
        "interval": 2592000,
        "aggregate": aggregate_monthly,
        "rules": build_monthly_proposals,
    },
}


def _period_start(period: str) -> datetime:
    now = datetime.now(timezone.utc)
    interval = SUPERVISOR_PERIODS[period]["interval"]
    return now - timedelta(seconds=interval)


def _build_summary(period: str, stats: dict) -> str:
    return (
        f"{period} izveštaj: {stats.get('total_bots', 0)} botova, "
        f"{stats.get('total_appointments', 0)} termina."
    )


async def _previous_weekly_totals(db_cfg: DatabaseConfig) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SupervisorReport)
            .where(SupervisorReport.period == "weekly")
            .order_by(SupervisorReport.created_at.desc())
            .limit(1)
        )
        row = result.scalars().first()
    return {"total_appointments": int(row.total_appointments) if row else 0}


async def _seed_last_run(db_cfg: DatabaseConfig) -> dict[str, datetime]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(
                SupervisorReport.period,
                func.max(SupervisorReport.created_at).label("last_created"),
            ).group_by(SupervisorReport.period)
        )
        return {period: last_created for period, last_created in result.all()}


async def _run_period(db_cfg: DatabaseConfig, period: str) -> None:
    spec = SUPERVISOR_PERIODS[period]
    stats = await spec["aggregate"](db_cfg)
    if period == "weekly":
        prev = await _previous_weekly_totals(db_cfg)
        items, critical = build_weekly_trends(stats, prev)
    else:
        items, critical = spec["rules"](stats)
    for crit in critical:
        req = EscalationRequest(
            source_bot_id=SUPERVISOR_BOT_ID,
            reason=crit["message"],
            severity=crit.get("severity", "warning"),
            details={"period": period},
        )
        await save_escalation(db_cfg, req)
    for item in items:
        action = item.get("action", "nothing")
        if action not in _INSIGHT_ACTIONS:
            action = "nothing"
        insight = MentorInsight(
            action=action,
            message=item["message"],
            severity=item.get("severity", "info"),
        )
        await save_insight_dedupe(db_cfg, SUPERVISOR_BOT_ID, insight)
    period_start = _period_start(period)
    report = SupervisorReport(
        period=period,
        period_start=period_start,
        period_end=period_start + timedelta(seconds=spec["interval"]),
        total_bots=stats.get("total_bots", 0),
        total_appointments=stats.get("total_appointments", 0),
        total_insights=stats.get("total_insights", 0),
        total_escalations=stats.get("total_escalations", 0),
        silent_bots=stats.get("silent_bots", 0),
        summary=_build_summary(period, stats),
        details_json=json.dumps(stats, default=str),
    )
    await save_supervisor_report(db_cfg, report)
    if father_ai_enabled():
        await _run_crew(db_cfg, period, stats)


async def _run_crew(db_cfg: DatabaseConfig, period: str, stats: dict) -> None:
    try:
        from src.crews.father.crew_supervisor import run_supervisor_crew

        await run_supervisor_crew(db_cfg, period, stats)
    except Exception:
        logger.exception("Crew supervisor failed for period %s", period)


async def supervisor_loop(app) -> None:
    db_cfg = app.get("db_cfg")
    if db_cfg:
        try:
            last_run = await _seed_last_run(db_cfg)
        except Exception:
            logger.exception("Supervisor last_run seed failed")
            last_run = {}
    else:
        last_run = {}
    while True:
        try:
            await asyncio.sleep(SUPERVISOR_CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            now = datetime.now(timezone.utc)
            for period, spec in SUPERVISOR_PERIODS.items():
                last = last_run.get(period)
                if last is None or now - last >= timedelta(seconds=spec["interval"]):
                    await _run_period(db_cfg, period)
                    last_run[period] = now
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Supervisor loop error")
