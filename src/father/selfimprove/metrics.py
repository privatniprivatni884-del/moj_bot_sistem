"""Aggregation functions for outcome measurements."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.analysis import aggregate_results
from src.father.selfimprove.experiment import list_experiments
from src.models.father import FATHER_SCHEMA, AiCostLog, AiDecision, OutcomeMeasurement

logger = logging.getLogger(__name__)

__all__ = [
    "get_outcomes_summary",
    "get_outcomes_by_gap_type",
    "get_recent_outcomes",
    "format_outcome_summary",
    "get_outcomes_trending",
    "get_outcome_measurements",
    "get_cost_overview",
    "get_cost_summary",
    "get_experiment_context",
]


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

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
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


async def get_cost_overview(
    days: int = 30,
    experiment_id: int | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        base = [AiCostLog.created_at >= cutoff, AiCostLog.bot_id.is_(None)]
        if experiment_id is not None:
            base.append(AiCostLog.experiment_id == experiment_id)
        overall = (
            select(
                func.coalesce(func.sum(AiCostLog.cost), 0),
                func.coalesce(func.sum(AiCostLog.input_tokens), 0),
                func.coalesce(func.sum(AiCostLog.output_tokens), 0),
                func.count(AiCostLog.id),
            ).where(*base)
        )
        by_model = (
            select(AiCostLog.model, func.coalesce(func.sum(AiCostLog.cost), 0), func.count(AiCostLog.id))
            .where(*base)
            .group_by(AiCostLog.model)
        )
        by_day = (
            select(
                func.date(AiCostLog.created_at),
                func.coalesce(func.sum(AiCostLog.cost), 0),
                func.count(AiCostLog.id),
            )
            .where(*base)
            .group_by(func.date(AiCostLog.created_at))
            .order_by(func.date(AiCostLog.created_at))
        )
        total_cost, in_tok, out_tok, calls = (await session.execute(overall)).one()
        model_rows = (await session.execute(by_model)).all()
        day_rows = (await session.execute(by_day)).all()

        bot_total = (
            select(func.coalesce(func.sum(AiCostLog.cost), 0))
            .where(
                AiCostLog.created_at >= cutoff,
                AiCostLog.bot_id.is_not(None),
            )
            .where(*([] if experiment_id is None else [AiCostLog.experiment_id == experiment_id]))
        )
        bot_total_cost = (await session.execute(bot_total)).scalar_one()

    return {
        "days": days,
        "total_cost": float(total_cost or 0),
        "total_input_tokens": int(in_tok or 0),
        "total_output_tokens": int(out_tok or 0),
        "total_calls": int(calls or 0),
        "by_model": {
            (m or "unknown"): {"cost": float(c or 0), "calls": int(n or 0)} for m, c, n in model_rows
        },
        "by_day": [
            {"date": str(d), "cost": float(c or 0), "calls": int(n or 0)} for d, c, n in day_rows
        ],
        "system_cost": True,
        "bot_scoped_cost": float(bot_total_cost or 0),
    }


async def get_cost_summary(
    bot_id: str,
    days: int = 30,
    windows: list[int] | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    if windows is None:
        windows = [7, 14, 30]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        cost_rows = (
            await session.execute(
                select(AiCostLog).where(
                    AiCostLog.bot_id == bot_id,
                    AiCostLog.created_at >= cutoff,
                )
            )
        ).scalars().all()
        meas_rows = (
            await session.execute(
                select(
                    OutcomeMeasurement.measurement_window_days,
                    OutcomeMeasurement.outcome_status,
                )
                .where(
                    OutcomeMeasurement.bot_id == bot_id,
                    OutcomeMeasurement.measured_at >= cutoff,
                )
                .distinct()
            )
        ).all()
    outcome_by_window: dict[int, set[str]] = {}
    for w, st in meas_rows:
        outcome_by_window.setdefault(w, set()).add(st)
    now = datetime.now(timezone.utc)
    rows: list[dict] = []
    for w in windows:
        bucket = [
            r
            for r in cost_rows
            if (now - r.created_at).days < w
        ]
        if not bucket:
            continue
        total_cost = sum(float(r.cost or 0) for r in bucket)
        tokens = sum(
            int(r.input_tokens or 0) + int(r.output_tokens or 0) for r in bucket
        )
        call_count = len(bucket)
        avg_cost = total_cost / call_count if call_count else 0.0
        statuses = outcome_by_window.get(w) or {None}
        for st in statuses:
            rows.append(
                {
                    "window_days": w,
                    "outcome_status": st,
                    "avg_cost": avg_cost,
                    "total_cost": total_cost,
                    "tokens": tokens,
                    "call_count": call_count,
                }
            )
    return rows


async def get_experiment_context(
    window_days: int = 7,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    experiments = await list_experiments(status=None)
    out = []
    for exp in experiments:
        try:
            results = await aggregate_results(exp.id, window_days=window_days, db_cfg=db_cfg)
            variants = [
                {
                    "variant_id": v.variant_id,
                    "variant_name": v.variant_name,
                    "is_control": v.is_control,
                    "sample_size": v.sample_size,
                    "question_reduction_rate": v.question_reduction_rate,
                    "p_value": v.p_value,
                    "outcome_status": v.outcome_status,
                    "cost_per_interaction": v.cost_per_interaction,
                    "tokens_per_interaction": v.tokens_per_interaction,
                    "success_rate": v.success_rate,
                }
                for v in results.variants
            ]
        except Exception:
            logger.exception("Aggregate results failed for experiment %s", exp.id)
            variants = []
        out.append(
            {
                "experiment_id": exp.id,
                "name": exp.name,
                "status": exp.status,
                "variant_type": exp.variant_type,
                "window_days": window_days,
                "variants": variants,
            }
        )
    return out
