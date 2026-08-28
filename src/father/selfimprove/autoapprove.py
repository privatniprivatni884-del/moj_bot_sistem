"""Auto-approve of complete, validated, low-risk gap proposals.

Only proposals whose details are fully extracted from the client's question
(no LLM fabrication), whose fields validate, and that pass all safety
guardrails are auto-applied. schedule_override is NEVER auto-applied.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.apply import apply_proposal
from src.models.father import AiDecision, AiDecisionLog

logger = logging.getLogger(__name__)

__all__ = [
    "ELIGIBLE_GAP_TYPES",
    "is_eligible_gap_type",
    "is_complete",
    "is_valid",
    "evaluate_and_autoapply",
]

ELIGIBLE_GAP_TYPES = frozenset({"service", "location", "kb_answer"})


def is_eligible_gap_type(details: dict) -> bool:
    return details.get("gap_type") in ELIGIBLE_GAP_TYPES


def _as_int(value) -> int | None:
    try:
        number = int(float(value))
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def is_complete(details: dict) -> bool:
    gap_type = details.get("gap_type")
    if gap_type == "service":
        return bool(
            details.get("name")
            and details.get("price") not in (None, "")
            and details.get("duration_minutes") not in (None, "")
        )
    if gap_type == "location":
        return bool(details.get("address"))
    if gap_type == "kb_answer":
        return bool(details.get("question") and details.get("answer"))
    return False


def is_valid(details: dict) -> bool:
    gap_type = details.get("gap_type")
    if gap_type == "service":
        return _as_int(details.get("price")) is not None and _as_int(details.get("duration_minutes")) is not None
    return True


def _env_bool(name: str, default: bool = False) -> bool:
    # Returns default if env var is unset; empty string "" -> False (not default)
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _parse_details(raw: str | dict) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


async def _load_decision(db_cfg: DatabaseConfig, decision_id: int) -> dict | None:
    """Reconstruct the decision dict from AiDecision (mirrors proposal_callbacks._load_decision)."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        dec = (await session.execute(select(AiDecision).where(AiDecision.id == decision_id))).scalar_one_or_none()
        if not dec:
            return None
        details = _parse_details(dec.details)
        return {
            "id": dec.id,
            "details": dec.details,
            "solution": dec.solution,
            "status": dec.status,
            "source_bot_id": details.get("source_bot_id"),
        }


async def _daily_auto_count(db_cfg: DatabaseConfig, start_of_day) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(func.count(AiDecisionLog.id)).where(
                AiDecisionLog.event_type == "applied",
                AiDecisionLog.actor == "auto",
                AiDecisionLog.created_at >= start_of_day,
            )
        )
        return result.scalar() or 0


async def _cooldown_active(db_cfg: DatabaseConfig, cooldown_days: int) -> bool:
    """True if any auto-applied decision measured worsened within cooldown window; fail closed."""
    sm = get_sessionmaker(db_cfg)
    cutoff = datetime.now(timezone.utc) - timedelta(days=cooldown_days)
    # Ensure timezone-aware for comparison with DateTime(timezone=True) columns
    if cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=timezone.utc)
    async with sm() as session:
        try:
            result = await session.execute(
                select(AiDecision.id).where(
                    AiDecision.reviewed_by == "auto",
                    AiDecision.outcome_status == "worsened",
                    AiDecision.last_measured_at >= cutoff,
                ).limit(1)
            )
            return result.scalar_one_or_none() is not None
        except Exception:
            logger.exception("Cooldown query failed; failing closed")
            return True


async def evaluate_and_autoapply(bot_id: str, decision_id: int, db_cfg: DatabaseConfig) -> bool:
    if not _env_bool("SELFIMPROVE_AUTO_APPROVE"):
        return False

    decision = await _load_decision(db_cfg, decision_id)
    if not decision:
        return False
    details = _parse_details(decision["details"])
    if not is_eligible_gap_type(details):
        return False
    if not is_complete(details):
        return False
    if not is_valid(details):
        return False

    start_of_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc)
    daily_cap = _env_int("AUTO_APPROVE_DAILY_CAP", 3)
    if await _daily_auto_count(db_cfg, start_of_day) >= daily_cap:
        logger.info("Auto-approve daily cap reached (%d)", daily_cap)
        return False

    if await _cooldown_active(db_cfg, _env_int("AUTO_APPROVE_COOLDOWN_DAYS", 7)):
        logger.info("Auto-approve paused (cooldown)")
        return False

    ok, msg = await apply_proposal(bot_id, decision)
    if not ok:
        logger.warning("Auto-approve apply failed (decision=%d): %s", decision_id, msg)
        return False

    # Explicit auto markers + audit (do not rely on apply_proposal's _record_applied)
    now = datetime.now(timezone.utc)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        if dec is None:
            return True  # already applied by apply_proposal; nothing more to mark
        previous_status = dec.status
        dec.status = "applied"
        dec.reviewed_by = "auto"
        dec.human_override = False
        dec.executed_at = now
        session.add(
            AiDecisionLog(
                decision_id=decision_id,
                event_type="applied",
                previous_status=previous_status,
                new_status="applied",
                actor="auto",
                notes="auto-approve",
            )
        )
        await session.commit()
    logger.info("Auto-applied decision %d (bot=%s)", decision_id, bot_id)
    return True
