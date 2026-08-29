from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy import text as sa_text

from src.config import DatabaseConfig
from src.crews.models import ClientInsight, EscalationRequest, MentorInsight
from src.database import get_engine, get_sessionmaker
from src.models.father import (
    AiDecision,
    AiDecisionLog,
    AiInsight,
    BotEvent,
    BotRegistry,
    MonthlyReport,
    SupervisorReport,
)
from src.services.timezone import now_aware

_OWNERS_SQL = """
SELECT o.id, o.telegram_id, o.business_name, o.timezone,
       COUNT(s.id) as service_count, COUNT(e.id) as employee_count
FROM {q}.owners o
LEFT JOIN {q}.services s ON s.owner_id = o.id
LEFT JOIN {q}.employees e ON e.owner_id = o.id
WHERE o.is_active = TRUE
GROUP BY o.id
ORDER BY o.id
{limit}
"""

_CLIENTS_SQL = """
SELECT a.client_name,
       COUNT(*) FILTER (WHERE a.status = 'cancelled') as cancellations,
       COUNT(*) FILTER (WHERE a.status = 'no_show') as no_shows
FROM {q}.appointments a
WHERE a.created_at > NOW() - INTERVAL '7 days'
GROUP BY a.client_name
ORDER BY cancellations DESC
LIMIT {limit}
"""


def _owner_map(r) -> dict:
    keys = ("id", "telegram_id", "business_name", "timezone", "service_count", "employee_count")
    return dict(zip(keys, r))


def _client_map(r) -> dict:
    keys = ("client_name", "cancellations", "no_shows")
    return dict(zip(keys, r))


async def get_upcoming_appointments(
    db_cfg: DatabaseConfig, bot_id: str, days: int = 2, tz: str = "Europe/Belgrade"
) -> dict:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    q = preparer.quote_schema(bot_id.replace("-", "_"))
    today = now_aware(tz).date()
    dates = [today + timedelta(days=i) for i in range(days)]
    in_clause = ", ".join(f":d{i}" for i in range(len(dates)))
    async with sm() as session:
        result = await session.execute(
            sa_text(
                f"SELECT a.appointment_date, COUNT(*) FROM {q}.appointments a "
                f"WHERE a.status = 'confirmed' AND a.appointment_date IN ({in_clause}) GROUP BY a.appointment_date"
            ).bindparams(**{f"d{i}": d for i, d in enumerate(dates)})
        )
        rows = dict(result.all())
    counts = {d: int(rows.get(d, 0)) for d in dates}
    return {"today": counts[today], "tomorrow": counts.get(today + timedelta(days=1), 0)}


def _build_insight(bot_id: str, insight: MentorInsight | ClientInsight) -> AiInsight:
    return AiInsight(
        bot_id=bot_id, insight_type=insight.action, severity=insight.severity,
        title=insight.action, message=insight.message,
        action_required=insight.action not in ("nothing",),
    )


async def save_insight_dedupe(
    db_cfg: DatabaseConfig,
    bot_id: str,
    insight: MentorInsight | ClientInsight,
) -> bool:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        existing = await session.execute(
            select(AiInsight).where(
                AiInsight.bot_id == bot_id,
                AiInsight.insight_type == insight.action,
                AiInsight.message == insight.message,
                AiInsight.dismissed_at.is_(None),
            ).limit(1)
        )
        row = existing.scalars().first()
        if row:
            row.updated_at = datetime.now(timezone.utc)
            await session.commit()
            return False
        session.add(_build_insight(bot_id, insight))
        await session.commit()
        return True


async def delete_insight(
    db_cfg: DatabaseConfig, bot_id: str, insight_type: str, message: str
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            delete(AiInsight).where(
                AiInsight.bot_id == bot_id,
                AiInsight.insight_type == insight_type,
                AiInsight.message == message,
                AiInsight.dismissed_at.is_(None),
            )
        )
        await session.commit()


async def save_insight(
    db_cfg: DatabaseConfig,
    bot_id: str,
    insight: MentorInsight | ClientInsight,
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(_build_insight(bot_id, insight))
        await session.commit()


async def save_decision(db_cfg: DatabaseConfig, decision: dict) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiDecision(
            decision_type=decision.get("decision_type", "unknown"),
            status=decision.get("status", "pending"), summary=decision.get("summary", ""),
            details=json.dumps(decision.get("details", {})),
            solution=json.dumps(decision.get("solution", {})),
            reviewed_by=decision.get("reviewed_by", "father"),
            escalated_to=decision.get("escalated_to"),
            risk_level=decision.get("risk_level", "info"),
            gap_key=decision.get("gap_key"),
        )
        session.add(record)
        await session.commit()
        return record.id


async def save_escalation(db_cfg: DatabaseConfig, req: EscalationRequest) -> int:
    return await save_decision(db_cfg, {
        "decision_type": "escalation", "status": "pending", "summary": req.reason,
        "escalated_to": "godfather", "risk_level": req.severity,
        "details": {"source_bot_id": req.source_bot_id, **req.details},
    })


async def log_decision_event(
    db_cfg: DatabaseConfig | None, decision_id: int, event_type: str, actor: str,
    prev_status: str | None = None, new_status: str = "", notes: str | None = None,
    session=None,
) -> None:
    if session is None:
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            record = AiDecisionLog(
                decision_id=decision_id, event_type=event_type, previous_status=prev_status,
                new_status=new_status, actor=actor, notes=notes,
            )
            session.add(record)
            await session.commit()
    else:
        record = AiDecisionLog(
            decision_id=decision_id, event_type=event_type, previous_status=prev_status,
            new_status=new_status, actor=actor, notes=notes,
        )
        session.add(record)
        await session.commit()


async def _active_child_bots(db_cfg: DatabaseConfig) -> list[tuple[str, str]]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry.bot_id).where(BotRegistry.is_active.is_(True))
        )
        return [(bot_id, bot_id.replace("-", "_")) for (bot_id,) in result.all()]


async def get_bots_with_pending_events(db_cfg: DatabaseConfig, limit: int = 50) -> list[str]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotEvent.bot_id)
            .join(BotRegistry, BotRegistry.bot_id == BotEvent.bot_id)
            .where(BotEvent.processed.is_(False), BotRegistry.is_active.is_(True))
            .group_by(BotEvent.bot_id).order_by(func.max(BotEvent.created_at).asc()).limit(limit)
        )
        return [row[0] for row in result.all()]


async def get_owner_data(db_cfg: DatabaseConfig, bot_id: str) -> dict | None:
    sm = get_sessionmaker(db_cfg)
    q = get_engine(db_cfg).dialect.identifier_preparer.quote_schema(bot_id.replace("-", "_"))
    async with sm() as session:
        result = await session.execute(sa_text(_OWNERS_SQL.replace("{q}", q).replace("{limit}", "LIMIT 1")))
        row = result.first()
    if not row:
        return None
    return {"bot_id": bot_id, **_owner_map(row)}


async def get_client_candidates(
    db_cfg: DatabaseConfig, bot_id: str, limit: int = 20
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    q = get_engine(db_cfg).dialect.identifier_preparer.quote_schema(bot_id.replace("-", "_"))
    async with sm() as session:
        result = await session.execute(sa_text(_CLIENTS_SQL.replace("{q}", q).replace("{limit}", str(limit))))
        rows = result.all()
    return [{"bot_id": bot_id, **_client_map(r)} for r in rows]


async def mark_events_processed(db_cfg: DatabaseConfig, bot_id: str) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(update(BotEvent).where(BotEvent.bot_id == bot_id, BotEvent.processed.is_(False)).values(processed=True))
        await session.commit()


async def update_analyzed_at(db_cfg: DatabaseConfig, bot_id: str) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(update(BotRegistry).where(BotRegistry.bot_id == bot_id).values(last_analyzed_at=datetime.now(timezone.utc)))
        await session.commit()


async def should_analyze(db_cfg: DatabaseConfig, bot_id: str, window_minutes: int = 15) -> bool:
    sm = get_sessionmaker(db_cfg)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
    async with sm() as session:
        result = await session.execute(select(BotRegistry.last_analyzed_at).where(BotRegistry.bot_id == bot_id))
        last = result.scalar_one_or_none()
    return last is None or last < cutoff


async def _query_schemas(db_cfg: DatabaseConfig, sql: str) -> list[tuple[str, list]]:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    results: list[tuple[str, list]] = []
    for bot_id, schema in await _active_child_bots(db_cfg):
        async with sm() as session:
            rows = (await session.execute(sa_text(sql.replace("{q}", preparer.quote_schema(schema))))).all()
        results.append((bot_id, rows))
    return results


async def get_owners_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    return [
        {"bot_id": bot_id, **_owner_map(r)}
        for bot_id, rows in await _query_schemas(db_cfg, _OWNERS_SQL.replace("{limit}", ""))
        for r in rows
    ]


async def get_clients_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    return [
        {"bot_id": bot_id, **_client_map(r)}
        for bot_id, rows in await _query_schemas(db_cfg, _CLIENTS_SQL.replace("{limit}", "20"))
        for r in rows
    ]


async def get_pending_decisions(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .where(AiDecision.status == "pending")
            .order_by(AiDecision.created_at.asc())
            .limit(50)
        )
        items = result.scalars().all()
    return [
        {
            "id": d.id, "decision_type": d.decision_type, "summary": d.summary,
            "details": _safe_json(d.details), "risk_level": d.risk_level,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]


def _safe_json(val: str) -> dict:
    try:
        return json.loads(val) if isinstance(val, str) else (val or {})
    except (json.JSONDecodeError, TypeError):
        return {}


async def _scalar_count(db_cfg: DatabaseConfig, stmt) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(stmt)
        return int(result.scalar_one() or 0)


async def _count_bots(db_cfg: DatabaseConfig) -> int:
    return await _scalar_count(
        db_cfg, select(func.count()).select_from(BotRegistry).where(BotRegistry.is_active.is_(True))
    )


async def _count_insights(db_cfg: DatabaseConfig, since: datetime) -> int:
    return await _scalar_count(
        db_cfg, select(func.count()).select_from(AiInsight).where(AiInsight.created_at >= since)
    )


async def _count_escalations(db_cfg: DatabaseConfig, since: datetime) -> int:
    return await _scalar_count(
        db_cfg, select(func.count()).select_from(AiDecision).where(AiDecision.created_at >= since, AiDecision.decision_type == "escalation")
    )


async def _count_silent_bots(db_cfg: DatabaseConfig, cutoff: datetime) -> int:
    return await _scalar_count(
        db_cfg, select(func.count()).select_from(BotRegistry).where(BotRegistry.is_active.is_(True), BotRegistry.status == "active", or_(BotRegistry.last_report_at.is_(None), BotRegistry.last_report_at < cutoff))
    )


async def _count_appointments_since(
    db_cfg: DatabaseConfig, schema: str, since: datetime
) -> int:
    sm = get_sessionmaker(db_cfg)
    q = get_engine(db_cfg).dialect.identifier_preparer.quote_schema(schema)
    async with sm() as session:
        result = await session.execute(
            sa_text(f"SELECT COUNT(*) FROM {q}.appointments WHERE status = 'confirmed' AND created_at >= :since").bindparams(since=since)
        )
        return int(result.scalar_one() or 0)


async def _aggregate_period(db_cfg: DatabaseConfig, since: datetime, cutoff: datetime) -> dict:
    total_appointments = 0
    for _bot_id, schema in await _active_child_bots(db_cfg):
        total_appointments += await _count_appointments_since(db_cfg, schema, since)
    return {
        "total_bots": await _count_bots(db_cfg),
        "total_appointments": total_appointments,
        "total_insights": await _count_insights(db_cfg, since),
        "total_escalations": await _count_escalations(db_cfg, since),
        "silent_bots": await _count_silent_bots(db_cfg, cutoff),
    }


async def aggregate_daily(db_cfg: DatabaseConfig, tz: str = "Europe/Belgrade") -> dict:
    since = now_aware(tz) - timedelta(hours=24)
    return await _aggregate_period(db_cfg, since, since)


async def aggregate_weekly(db_cfg: DatabaseConfig, tz: str = "Europe/Belgrade") -> dict:
    since = now_aware(tz) - timedelta(days=7)
    return await _aggregate_period(db_cfg, since, since)


async def aggregate_monthly(db_cfg: DatabaseConfig, month: str | None = None) -> dict:
    if month is None:
        month = now_aware().strftime("%Y-%m")
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(select(MonthlyReport).where(MonthlyReport.month == month))
        rows = result.scalars().all()
    return {
        "month": month,
        "total_bots": len(rows),
        "total_appointments": sum(r.total_appointments for r in rows),
        "total_revenue": sum(r.total_revenue for r in rows),
        "new_clients": sum(r.new_clients for r in rows),
        "returning_clients": sum(r.returning_clients for r in rows),
    }


async def save_supervisor_report(db_cfg: DatabaseConfig, report: SupervisorReport) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(report)
        await session.commit()
        return report.id
