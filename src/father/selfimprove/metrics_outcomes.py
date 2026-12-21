"""Aggregation functions for outcome measurements."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA, AiDecision, OutcomeMeasurement

logger = logging.getLogger(__name__)


async def get_outcomes_summary(bot_id: str, db_cfg: DatabaseConfig | None = None) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total_q = select(func.count(AiDecision.id)).where(
            AiDecision.details.contains(f'"source_bot_id": "{bot_id}"'),
            AiDecision.status == "applied",
        )
        total = (await session.execute(total_q)).scalar() or 0

        measured_q = (
            select(OutcomeMeasurement.outcome_status, func.count(OutcomeMeasurement.id))
            .where(OutcomeMeasurement.bot_id == bot_id)
            .group_by(OutcomeMeasurement.outcome_status)
        )
        rows = (await session.execute(measured_q)).all()
        by_status = {r[0]: r[1] for r in rows}

        return {
            "total_decisions": total,
            "measured": sum(by_status.values()),
            "improved": by_status.get("improved", 0),
            "no_change": by_status.get("no_change", 0),
            "worsened": by_status.get("worsened", 0),
            "insufficient_data": by_status.get("insufficient_data", 0),
        }


async def get_outcomes_by_gap_type(bot_id: str, db_cfg: DatabaseConfig | None = None) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(
                AiDecision.details,
                OutcomeMeasurement.outcome_status,
                func.count(OutcomeMeasurement.id),
            )
            .join(OutcomeMeasurement, AiDecision.id == OutcomeMeasurement.decision_id)
            .where(AiDecision.details.contains(f'"source_bot_id": "{bot_id}"'))
            .group_by(AiDecision.details, OutcomeMeasurement.outcome_status)
        )
        rows = (await session.execute(q)).all()
        result: dict[str, dict[str, int]] = {}
        for details_raw, status, count in rows:
            try:
                details = json.loads(details_raw) if isinstance(details_raw, str) else {}
            except Exception:
                details = {}
            gap_type = details.get("gap_type", "unknown")
            if gap_type not in result:
                result[gap_type] = {}
            result[gap_type][status] = count
        return result


async def get_recent_outcomes(
    bot_id: str, days: int = 7, db_cfg: DatabaseConfig | None = None
) -> list[dict]:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(OutcomeMeasurement, AiDecision.summary)
            .join(AiDecision, AiDecision.id == OutcomeMeasurement.decision_id)
            .where(
                OutcomeMeasurement.bot_id == bot_id,
                OutcomeMeasurement.measured_at >= cutoff,
            )
            .order_by(OutcomeMeasurement.measured_at.desc())
        )
        rows = (await session.execute(q)).all()
        return [
            {
                "decision_id": m.decision_id,
                "summary": summary or "",
                "metric_type": m.metric_type,
                "metric_value": m.metric_value,
                "window_days": m.measurement_window_days,
                "outcome_status": m.outcome_status,
                "p_value": m.p_value,
                "measured_at": m.measured_at.isoformat() if m.measured_at else None,
            }
            for m, summary in rows
        ]


def format_outcome_summary(data: dict) -> str:
    total = data.get("total_decisions", 0)
    improved = data.get("improved", 0)
    no_change = data.get("no_change", 0)
    worsened = data.get("worsened", 0)
    insufficient = data.get("insufficient_data", 0)

    if total == 0:
        return "Nema merenih predloga."

    lines = [
        f"📊 Ukupno primenjenih: {total}",
        f"   ✅ Poboljšano: {improved}",
        f"   ➖ Bez promene: {no_change}",
        f"   ⚠️ Pogoršano: {worsened}",
        f"   📭 Nedovoljno podataka: {insufficient}",
    ]
    return "\n".join(lines)


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config
    from src.models.father.utils import rebind_father_schema

    default_cfg = load_config("config")
    # Rebind all father model tables to the active schema (father1) so queries
    # resolve correctly regardless of the original model __table_args__ schema.
    rebind_father_schema("father1")
    # The father bot runs with --schema father1; metrics queries must use the same schema.
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema="father1",
    )


async def get_outcomes_trending(
    bot_id: str,
    days: int = 30,
    windows: list[int] | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    active = windows or [1, 7, 30, 90]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(
                func.date(OutcomeMeasurement.measured_at),
                OutcomeMeasurement.measurement_window_days,
                OutcomeMeasurement.outcome_status,
                func.count(OutcomeMeasurement.id),
            )
            .where(
                OutcomeMeasurement.bot_id == bot_id,
                OutcomeMeasurement.measured_at >= cutoff,
                OutcomeMeasurement.measurement_window_days.in_(active),
            )
            .group_by(
                func.date(OutcomeMeasurement.measured_at),
                OutcomeMeasurement.measurement_window_days,
                OutcomeMeasurement.outcome_status,
            )
            .order_by(func.date(OutcomeMeasurement.measured_at))
        )
        rows = (await session.execute(q)).all()
    by_window: dict[int, dict[str, dict]] = {}
    for d, w, status, cnt in rows:
        day = by_window.setdefault(w, {})
        entry = day.setdefault(
            str(d),
            {"date": str(d), "improved": 0, "no_change": 0, "worsened": 0, "insufficient_data": 0, "total": 0},
        )
        status = status or "insufficient_data"
        if status in entry:
            entry[status] += cnt
            entry["total"] += cnt
    return {"windows": {w: list(by_window.get(w, {}).values()) for w in active}}


async def get_outcome_measurements(
    bot_id: str,
    window_days: int | None = None,
    status: str | None = None,
    limit: int = 100,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(OutcomeMeasurement, AiDecision.summary, AiDecision.details)
            .join(AiDecision, AiDecision.id == OutcomeMeasurement.decision_id)
            .where(OutcomeMeasurement.bot_id == bot_id)
        )
        if window_days is not None:
            q = q.where(OutcomeMeasurement.measurement_window_days == window_days)
        if status is not None:
            q = q.where(OutcomeMeasurement.outcome_status == status)
        q = q.order_by(OutcomeMeasurement.measured_at.desc()).limit(limit)
        rows = (await session.execute(q)).all()
    result = []
    for m, summary, details in rows:
        try:
            parsed = json.loads(details) if isinstance(details, str) else (details or {})
        except Exception:
            parsed = {}
        result.append(
            {
                "decision_id": m.decision_id,
                "summary": summary or "",
                "gap_type": parsed.get("gap_type", "unknown"),
                "metric_type": m.metric_type,
                "metric_value": m.metric_value,
                "window_days": m.measurement_window_days,
                "outcome_status": m.outcome_status,
                "p_value": m.p_value,
                "measured_at": m.measured_at.isoformat() if m.measured_at else None,
            }
        )
    return result
