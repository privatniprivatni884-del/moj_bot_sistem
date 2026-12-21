"""Cost aggregation functions for outcome measurements."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA, AiCostLog, OutcomeMeasurement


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


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config
    from src.models.father.utils import rebind_father_schema

    default_cfg = load_config("config")
    rebind_father_schema("father1")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema="father1",
    )
