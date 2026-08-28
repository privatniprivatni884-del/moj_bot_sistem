"""Core outcome measurement logic for applied AI proposals."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import (
    FATHER_SCHEMA,
    AiDecision,
    OutcomeMeasurement,
    QuestionLog,
)

logger = logging.getLogger(__name__)

__all__ = [
    "measure_outcome",
    "get_decisions_ready_for_measurement",
    "backfill_all",
    "get_windows",
    "MIN_SAMPLE_SIZE",
]

MIN_SAMPLE_SIZE = int(os.environ.get("OUTCOME_MIN_SAMPLE_SIZE", "5"))
SIGNIFICANCE_THRESHOLD = float(os.environ.get("OUTCOME_SIGNIFICANCE_THRESHOLD", "0.05"))
IMPROVEMENT_THRESHOLD = float(os.environ.get("OUTCOME_IMPROVEMENT_THRESHOLD", "0.10"))


def get_windows() -> list[int]:
    raw = os.environ.get("OUTCOME_WINDOWS_DAYS", "1,7,30,90")
    return [int(w.strip()) for w in raw.split(",") if w.strip()]


def _now_aware() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime) -> datetime:
    """Return dt as tz-aware (UTC assumed when naive).

    DB-backed DateTime(timezone=True) values arrive offset-naive on sqlite but
    offset-aware on postgres; normalize before comparing against _now_aware().
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _classify_outcome(
    reduction: float,
    p_value: float,
    before_count: int = 999,
) -> str:
    if before_count < MIN_SAMPLE_SIZE:
        return "insufficient_data"
    if p_value < SIGNIFICANCE_THRESHOLD and reduction > IMPROVEMENT_THRESHOLD:
        return "improved"
    if p_value < SIGNIFICANCE_THRESHOLD and reduction < -IMPROVEMENT_THRESHOLD:
        return "worsened"
    return "no_change"


def _proportion_z_test(count_before: int, count_after: int) -> float:
    """Two-proportion z-test. Returns p-value (two-tailed).

    H0: p_before == p_after (no change in question rate)
    """
    import math

    n1 = max(count_before + count_after, 1)
    n2 = max(count_before + count_after, 1)
    p1 = count_before / n1 if n1 else 0
    p2 = count_after / n2 if n2 else 0
    p_pool = (count_before + count_after) / (n1 + n2) if (n1 + n2) else 0

    se = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2)) if (n1 + n2) else 1
    if se == 0:
        return 1.0
    z = (p1 - p2) / se
    # Approximate two-tailed p-value from z
    return 2 * (1 - _norm_cdf(abs(z)))


def _norm_cdf(x: float) -> float:
    """Approximate standard normal CDF."""
    import math
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _get_intent_for_decision(decision: AiDecision) -> str | None:
    details = _parse_json(decision.details)
    gap_type = details.get("gap_type")
    mapping = {
        "service": "price",
        "location": "location",
        "schedule_override": "schedule",
        "kb_answer": None,  # kb uses exact match, not intent
    }
    return mapping.get(gap_type)


def _get_bot_id_for_decision(decision: AiDecision) -> str:
    """Extract source bot id from decision details (source_bot_id) or gap_key."""
    details = _parse_json(decision.details)
    source_bot_id = details.get("source_bot_id")
    if source_bot_id:
        return str(source_bot_id)
    # Fallback: gap_key format is "bot_id:gap_type:name"
    gap_key = decision.gap_key or ""
    if ":" in gap_key:
        return gap_key.split(":", 1)[0]
    return ""


def _parse_json(raw: str | dict) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


async def _count_questions_before(
    session, bot_id: str, executed_at: datetime, window_days: int, intent: str | None
) -> int:
    start = executed_at - timedelta(days=window_days)
    end = executed_at
    query = select(func.count(QuestionLog.id)).where(
        QuestionLog.bot_id == bot_id,
        QuestionLog.created_at >= start,
        QuestionLog.created_at < end,
    )
    if intent:
        query = query.where(QuestionLog.detected_intent == intent)
    result = await session.execute(query)
    return result.scalar() or 0


async def _count_questions_after(
    session, bot_id: str, executed_at: datetime, window_days: int, intent: str | None
) -> int:
    start = executed_at
    end = executed_at + timedelta(days=window_days)
    query = select(func.count(QuestionLog.id)).where(
        QuestionLog.bot_id == bot_id,
        QuestionLog.created_at >= start,
        QuestionLog.created_at < end,
    )
    if intent:
        query = query.where(QuestionLog.detected_intent == intent)
    result = await session.execute(query)
    return result.scalar() or 0


async def measure_outcome(
    decision_id: int,
    window_days: int,
    db_cfg: DatabaseConfig | None = None,
) -> OutcomeMeasurement | None:
    """Measure outcome for a single decision at a given window."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        decision = await session.get(AiDecision, decision_id)
        if not decision or not decision.executed_at:
            return None

        executed_at = _ensure_aware(decision.executed_at)
        after_end = executed_at + timedelta(days=window_days)
        if after_end > _now_aware():
            return None

        intent = _get_intent_for_decision(decision)
        bot_id = _get_bot_id_for_decision(decision)
        before_count = await _count_questions_before(
            session, bot_id, executed_at, window_days, intent
        )
        after_count = await _count_questions_after(
            session, bot_id, executed_at, window_days, intent
        )

        if before_count < MIN_SAMPLE_SIZE:
            status = "insufficient_data"
            reduction = 0.0
            p_val = 1.0
        else:
            reduction = (before_count - after_count) / before_count
            p_val = _proportion_z_test(before_count, after_count)
            status = _classify_outcome(reduction, p_val, before_count)

        details = {
            "before_count": before_count,
            "after_count": after_count,
            "intent": intent,
        }

        measurement = OutcomeMeasurement(
            decision_id=decision_id,
            bot_id=bot_id,
            metric_type="question_reduction",
            metric_value=reduction,
            measurement_window_days=window_days,
            sample_before=before_count,
            sample_after=after_count,
            p_value=p_val,
            outcome_status=status,
            details=json.dumps(details),
        )
        session.add(measurement)

        # Update decision's outcome_status to latest window
        decision.outcome_status = status
        decision.last_measured_at = _now_aware()
        if not decision.first_measured_at:
            decision.first_measured_at = _now_aware()

        await session.commit()
        return measurement


async def get_decisions_ready_for_measurement(
    window_days: int,
    db_cfg: DatabaseConfig | None = None,
) -> list[AiDecision]:
    """Get applied decisions where executed_at + window <= now."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    sm = get_sessionmaker(db_cfg)
    cutoff = _now_aware() - timedelta(days=window_days)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision).where(
                AiDecision.status == "applied",
                AiDecision.executed_at.isnot(None),
                AiDecision.executed_at <= cutoff,
            )
        )
        return list(result.scalars().all())


async def backfill_all(
    windows: list[int] | None = None,
    min_sample: int = MIN_SAMPLE_SIZE,
    db_cfg: DatabaseConfig | None = None,
) -> list[OutcomeMeasurement]:
    """Backfill measurements for all applied decisions."""
    if windows is None:
        windows = get_windows()
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    results = []
    for window in windows:
        decisions = await get_decisions_ready_for_measurement(window, db_cfg)
        for d in decisions:
            m = await measure_outcome(d.id, window, db_cfg)
            if m:
                results.append(m)
    return results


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
