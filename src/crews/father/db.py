from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy import text as sa_text

from src.config import DatabaseConfig
from src.crews.models import ClientInsight, EscalationRequest, MentorInsight
from src.database import get_engine, get_sessionmaker
from src.models.father import AiDecision, AiDecisionLog, AiInsight, BotEvent, BotRegistry
from src.services.timezone import now_aware


async def get_upcoming_appointments(
    db_cfg: DatabaseConfig, bot_id: str, days: int = 2, tz: str = "Europe/Belgrade"
) -> dict:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    q = preparer.quote_schema(bot_id.replace("-", "_"))
    today = now_aware(tz).date()
    dates = [today + timedelta(days=i) for i in range(days)]
    params = {f"d{i}": d for i, d in enumerate(dates)}
    in_clause = ", ".join(f":d{i}" for i in range(len(dates)))
    async with sm() as session:
        result = await session.execute(
            sa_text(
                f"""
                SELECT a.appointment_date, COUNT(*)
                FROM {q}.appointments a
                WHERE a.status = 'confirmed'
                  AND a.appointment_date IN ({in_clause})
                GROUP BY a.appointment_date
                """
            ).bindparams(**params)
        )
        rows = dict(result.all())
    counts = {d: int(rows.get(d, 0)) for d in dates}
    return {
        "today": counts.get(today, 0),
        "tomorrow": counts.get(today + timedelta(days=1), 0),
    }


async def save_insight_dedupe(
    db_cfg: DatabaseConfig,
    bot_id: str,
    insight: MentorInsight | ClientInsight,
) -> bool:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        existing = await session.execute(
            select(AiInsight)
            .where(
                AiInsight.bot_id == bot_id,
                AiInsight.insight_type == insight.action,
                AiInsight.message == insight.message,
                AiInsight.dismissed_at.is_(None),
            )
            .limit(1)
        )
        row = existing.scalars().first()
        if row:
            row.updated_at = datetime.now(timezone.utc)
            await session.commit()
            return False
        record = AiInsight(
            bot_id=bot_id,
            insight_type=insight.action,
            severity=insight.severity,
            title=insight.action,
            message=insight.message,
            action_required=insight.action not in ("nothing",),
        )
        session.add(record)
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
        record = AiInsight(
            bot_id=bot_id,
            insight_type=insight.action,
            severity=insight.severity,
            title=insight.action,
            message=insight.message,
            action_required=insight.action not in ("nothing",),
        )
        session.add(record)
        await session.commit()


async def save_decision(db_cfg: DatabaseConfig, decision: dict) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiDecision(
            decision_type=decision.get("decision_type", "unknown"),
            status=decision.get("status", "pending"),
            summary=decision.get("summary", ""),
            details=json.dumps(decision.get("details", {})),
            solution=json.dumps(decision.get("solution", {})),
            reviewed_by=decision.get("reviewed_by", "father"),
            escalated_to=decision.get("escalated_to"),
            risk_level=decision.get("risk_level", "info"),
        )
        session.add(record)
        await session.commit()
        return record.id


async def save_escalation(db_cfg: DatabaseConfig, req: EscalationRequest) -> int:
    return await save_decision(
        db_cfg,
        {
            "decision_type": "escalation",
            "status": "pending",
            "summary": req.reason,
            "escalated_to": "godfather",
            "risk_level": req.severity,
            "details": {"source_bot_id": req.source_bot_id, **req.details},
        },
    )


async def log_decision_event(
    db_cfg: DatabaseConfig,
    decision_id: int,
    event_type: str,
    actor: str,
    prev_status: str | None = None,
    new_status: str = "",
    notes: str | None = None,
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiDecisionLog(
            decision_id=decision_id,
            event_type=event_type,
            previous_status=prev_status,
            new_status=new_status,
            actor=actor,
            notes=notes,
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
    """Bots that have unprocessed events — drives hybrid change detection."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotEvent.bot_id)
            .join(BotRegistry, BotRegistry.bot_id == BotEvent.bot_id)
            .where(BotEvent.processed.is_(False), BotRegistry.is_active.is_(True))
            .group_by(BotEvent.bot_id)
            .order_by(func.max(BotEvent.created_at).asc())
            .limit(limit)
        )
        return [row[0] for row in result.all()]


async def get_owner_data(db_cfg: DatabaseConfig, bot_id: str) -> dict | None:
    """Owner data for a single bot schema (no full scan)."""
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    q = preparer.quote_schema(bot_id.replace("-", "_"))
    async with sm() as session:
        result = await session.execute(
            sa_text(f"""
                SELECT o.id, o.telegram_id, o.business_name, o.timezone,
                       COUNT(s.id) as service_count,
                       COUNT(e.id) as employee_count
                FROM {q}.owners o
                LEFT JOIN {q}.services s ON s.owner_id = o.id
                LEFT JOIN {q}.employees e ON e.owner_id = o.id
                WHERE o.is_active = TRUE
                GROUP BY o.id
                ORDER BY o.id
                LIMIT 1
            """)
        )
        row = result.first()
    if not row:
        return None
    return {
        "bot_id": bot_id,
        "id": row[0],
        "telegram_id": row[1],
        "business_name": row[2],
        "timezone": row[3],
        "service_count": row[4],
        "employee_count": row[5],
    }


async def get_client_candidates(
    db_cfg: DatabaseConfig, bot_id: str, limit: int = 20
) -> list[dict]:
    """Client activity candidates for a single bot schema (no full scan)."""
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    q = preparer.quote_schema(bot_id.replace("-", "_"))
    async with sm() as session:
        result = await session.execute(
            sa_text(f"""
                SELECT
                    a.client_name,
                    COUNT(*) FILTER (WHERE a.status = 'cancelled') as cancellations,
                    COUNT(*) FILTER (WHERE a.status = 'no_show') as no_shows
                FROM {q}.appointments a
                WHERE a.created_at > NOW() - INTERVAL '7 days'
                GROUP BY a.client_name
                ORDER BY cancellations DESC
                LIMIT {int(limit)}
            """)
        )
        rows = result.all()
    return [
        {
            "bot_id": bot_id,
            "client_name": r[0],
            "cancellations": r[1],
            "no_shows": r[2],
        }
        for r in rows
    ]


async def mark_events_processed(db_cfg: DatabaseConfig, bot_id: str) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            update(BotEvent)
            .where(BotEvent.bot_id == bot_id, BotEvent.processed.is_(False))
            .values(processed=True)
        )
        await session.commit()


async def update_analyzed_at(db_cfg: DatabaseConfig, bot_id: str) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            update(BotRegistry)
            .where(BotRegistry.bot_id == bot_id)
            .values(last_analyzed_at=datetime.now(timezone.utc))
        )
        await session.commit()


async def should_analyze(db_cfg: DatabaseConfig, bot_id: str, window_minutes: int = 15) -> bool:
    sm = get_sessionmaker(db_cfg)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry.last_analyzed_at).where(BotRegistry.bot_id == bot_id)
        )
        last = result.scalar_one_or_none()
    return last is None or last < cutoff


async def get_owners_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    results: list[dict] = []
    for bot_id, schema in await _active_child_bots(db_cfg):
        q = preparer.quote_schema(schema)
        async with sm() as session:
            result = await session.execute(
                sa_text(f"""
                    SELECT o.id, o.telegram_id, o.business_name, o.timezone,
                           COUNT(s.id) as service_count,
                           COUNT(e.id) as employee_count
                    FROM {q}.owners o
                    LEFT JOIN {q}.services s ON s.owner_id = o.id
                    LEFT JOIN {q}.employees e ON e.owner_id = o.id
                    WHERE o.is_active = TRUE
                    GROUP BY o.id
                    ORDER BY o.id
                """)
            )
            rows = result.all()
        results.extend(
            {
                "bot_id": bot_id,
                "id": r[0],
                "telegram_id": r[1],
                "business_name": r[2],
                "timezone": r[3],
                "service_count": r[4],
                "employee_count": r[5],
            }
            for r in rows
        )
    return results


async def get_clients_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    results: list[dict] = []
    for bot_id, schema in await _active_child_bots(db_cfg):
        q = preparer.quote_schema(schema)
        async with sm() as session:
            result = await session.execute(
                sa_text(f"""
                    SELECT
                        a.client_name,
                        COUNT(*) FILTER (WHERE a.status = 'cancelled') as cancellations,
                        COUNT(*) FILTER (WHERE a.status = 'no_show') as no_shows
                    FROM {q}.appointments a
                    WHERE a.created_at > NOW() - INTERVAL '7 days'
                    GROUP BY a.client_name
                    ORDER BY cancellations DESC
                    LIMIT 20
                """)
            )
            rows = result.all()
        results.extend(
            {
                "bot_id": bot_id,
                "client_name": r[0],
                "cancellations": r[1],
                "no_shows": r[2],
            }
            for r in rows
        )
    return results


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
            "id": d.id,
            "decision_type": d.decision_type,
            "summary": d.summary,
            "details": _safe_json(d.details),
            "risk_level": d.risk_level,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]


def _safe_json(val: str) -> dict:
    try:
        return json.loads(val) if isinstance(val, str) else (val or {})
    except (json.JSONDecodeError, TypeError):
        return {}
