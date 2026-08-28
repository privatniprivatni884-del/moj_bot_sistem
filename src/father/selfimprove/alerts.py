"""Negative outcome alerts and optional auto-rollback."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA, AiDecision, AiDecisionLog, OutcomeMeasurement

logger = logging.getLogger(__name__)

__all__ = [
    "check_negative_outcomes",
    "try_auto_rollback",
    "should_alert",
    "should_rollback",
    "format_alert_message",
]

_ROLLBACK_P_THRESHOLD = 0.01


def should_alert(outcome_status: str, p_value: float) -> bool:
    return outcome_status == "worsened"


def should_rollback(outcome_status: str, p_value: float, auto_rollback: bool) -> bool:
    return (
        auto_rollback
        and outcome_status == "worsened"
        and p_value is not None
        and p_value < _ROLLBACK_P_THRESHOLD
    )


def format_alert_message(
    decision_id: int,
    metric_type: str,
    metric_value: float,
    p_value: float | None,
    bot_id: str,
) -> str:
    pct = f"{metric_value:.1%}" if metric_value is not None else "N/A"
    p_str = f"{p_value:.3f}" if p_value is not None else "N/A"
    return (
        f"⚠️ Negativan ishod predloga\n"
        f"Decision #{decision_id} | Bot: {bot_id}\n"
        f"Metrika: {metric_type} | Vrednost: {pct}\n"
        f"p-value: {p_str}"
    )


async def check_negative_outcomes(
    bot_id: str | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    """Find recent worsened measurements and return alert info."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = select(OutcomeMeasurement).where(
            OutcomeMeasurement.outcome_status == "worsened"
        )
        if bot_id:
            q = q.where(OutcomeMeasurement.bot_id == bot_id)
        result = await session.execute(q)
        measurements = result.scalars().all()

        alerts = []
        for m in measurements:
            if should_alert(m.outcome_status, m.p_value):
                msg = format_alert_message(
                    decision_id=m.decision_id,
                    metric_type=m.metric_type,
                    metric_value=m.metric_value,
                    p_value=m.p_value,
                    bot_id=m.bot_id,
                )
                alerts.append(
                    {
                        "measurement_id": m.id,
                        "decision_id": m.decision_id,
                        "bot_id": m.bot_id,
                        "message": msg,
                    }
                )
                logger.warning(msg)
        return alerts


async def try_auto_rollback(
    decision_id: int,
    db_cfg: DatabaseConfig | None = None,
) -> bool:
    """Attempt auto-rollback if enabled and evidence is strong."""
    auto_rollback = os.environ.get("AUTO_ROLLBACK_ENABLED", "false").lower() == "true"
    if not auto_rollback:
        return False

    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get latest worsened measurement for this decision
        q = (
            select(OutcomeMeasurement)
            .where(
                OutcomeMeasurement.decision_id == decision_id,
                OutcomeMeasurement.outcome_status == "worsened",
            )
            .order_by(OutcomeMeasurement.measured_at.desc())
            .limit(1)
        )
        result = await session.execute(q)
        measurement = result.scalar_one_or_none()
        if not measurement:
            return False

        if not should_rollback("worsened", measurement.p_value, auto_rollback):
            return False

        decision = await session.get(AiDecision, decision_id)
        if not decision:
            return False

        rollback_info = {
            "action": "disable_proposal",
            "target_id": decision_id,
            "reason": "outcome_worsened",
            "triggered_by": "outcome_tracker",
            "triggered_at": datetime.now(timezone.utc).isoformat(),
        }
        decision.rollback_info = json.dumps(rollback_info)
        decision.status = "rolled_back"

        session.add(
            AiDecisionLog(
                decision_id=decision_id,
                event_type="auto_rollback",
                previous_status="applied",
                new_status="rolled_back",
                actor="outcome_tracker",
                notes=f"p={measurement.p_value:.3f}, reduction={measurement.metric_value:.1%}",
            )
        )
        await session.commit()
        logger.warning("Auto-rollback executed for decision %d", decision_id)
        return True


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
