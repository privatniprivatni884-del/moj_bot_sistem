from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select, update

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import AiCostLog, AiDecision


async def get_pending_escalations(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .where(
                AiDecision.status == "pending",
                AiDecision.escalated_to == "godfather",
            )
            .order_by(AiDecision.created_at.asc())
            .limit(50)
        )
        items = result.scalars().all()
    return [
        {
            "id": d.id,
            "bot_id": _safe_json(d.details).get("source_bot_id"),
            "decision_type": d.decision_type,
            "summary": d.summary,
            "details": _safe_json(d.details),
            "risk_level": d.risk_level,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]


async def update_decision_status(
    db_cfg: DatabaseConfig | None,
    decision_id: int,
    new_status: str,
    reviewed_by: str,
    solution: dict | None = None,
    sessionmaker_override=None,
) -> None:
    sm = sessionmaker_override or get_sessionmaker(db_cfg)
    async with sm() as session:
        values = {
            "status": new_status,
            "reviewed_by": reviewed_by,
            "solution": json.dumps(solution or {}),
            "updated_at": datetime.now(timezone.utc),
        }
        # SI-1b: set executed_at when decision is applied
        if new_status == "applied":
            values["executed_at"] = datetime.now(timezone.utc)

        stmt = (
            update(AiDecision)
            .where(AiDecision.id == decision_id)
            .values(**values)
        )
        await session.execute(stmt)
        await session.commit()

    from src.crews.father.db import log_decision_event

    log_sm = sessionmaker_override or get_sessionmaker(db_cfg)
    async with log_sm() as log_session:
        await log_decision_event(
            db_cfg,
            decision_id,
            "reviewed",
            reviewed_by,
            prev_status="pending",
            new_status=new_status,
            session=log_session,
        )


async def mark_proposal_notified(db_cfg: DatabaseConfig, decision_id: int, verdict: str) -> None:
    """Označi content_gap predlog kao dostavljen vlasniku (details.notified)."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        if dec is None:
            return
        details = _safe_json(dec.details)
        details["notified"] = True
        details["notified_at"] = datetime.now(timezone.utc).isoformat()
        details["notified_verdict"] = verdict
        dec.details = json.dumps(details)
        await session.commit()


async def has_weekly_review_run_this_week(db_cfg: DatabaseConfig) -> bool:
    from src.models.father import AiDecisionLog

    week_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecisionLog)
            .where(
                AiDecisionLog.event_type == "weekly_review",
                AiDecisionLog.created_at >= week_start,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None


async def get_decisions_for_weekly_review(db_cfg: DatabaseConfig) -> list[dict]:
    week_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .where(AiDecision.created_at >= week_start)
            .order_by(AiDecision.created_at.desc())
            .limit(100)
        )
        items = result.scalars().all()
    return [
        {
            "id": d.id,
            "decision_type": d.decision_type,
            "status": d.status,
            "summary": d.summary,
            "reviewed_by": d.reviewed_by,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]


async def save_cost_log(
    db_cfg: DatabaseConfig,
    agent_role: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cost: float,
    duration_ms: int,
    success: bool = True,
    error_message: str | None = None,
    bot_id: str | None = None,
) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiCostLog(
            agent_role=agent_role,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
            duration_ms=duration_ms,
            success=success,
            error_message=error_message,
            bot_id=bot_id,
        )
        session.add(record)
        await session.commit()
        return record.id


def _safe_json(val: str) -> dict:
    try:
        return json.loads(val) if isinstance(val, str) else (val or {})
    except (json.JSONDecodeError, TypeError):
        return {}
