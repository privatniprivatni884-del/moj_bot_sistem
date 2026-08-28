from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.config import DatabaseConfig
from src.crews.father.db import save_decision
from src.database import get_sessionmaker
from src.father.selfimprove.autoapprove import evaluate_and_autoapply
from src.father.selfimprove.detect import GapProposal
from src.models.father import AiDecision

logger = logging.getLogger(__name__)

# Konfiguracija (spec §8): mogu se overrajdovati preko env varova,
# inače padaju na module konstante (defaulti) ispod.
MAX_PROPOSALS_PER_BOT_DAY = 5
PROPOSAL_TTL_DAYS = 7
NOTIFY_CLIENT_ON_APPLY = False


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _gap_key(bot_id: str, proposal: GapProposal) -> str:
    name = proposal.suggestion.get("name") or proposal.suggestion.get("question") or ""
    return f"{bot_id}:{proposal.gap_type}:{name}"


async def _bump_existing(db_cfg: DatabaseConfig, gap_key: str) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        row = (
            await session.execute(
                select(AiDecision).where(
                    AiDecision.decision_type == "content_gap",
                    AiDecision.status == "pending",
                    AiDecision.gap_key == gap_key,
                )
            )
        ).scalars().first()
        if row is None:
            return
        details = json.loads(row.details or "{}")
        details["repeat_count"] = int(details.get("repeat_count", 1)) + 1
        row.details = json.dumps(details)
        await session.commit()


async def create_or_bump_proposal(db_cfg: DatabaseConfig, bot_id: str, proposal: GapProposal) -> int | None:
    sm = get_sessionmaker(db_cfg)
    gap_key = _gap_key(bot_id, proposal)
    max_per_day = _env_int("SELFIMPROVE_MAX_PROPOSALS_PER_BOT_DAY", MAX_PROPOSALS_PER_BOT_DAY)
    ttl_days = _env_int("SELFIMPROVE_PROPOSAL_TTL_DAYS", PROPOSAL_TTL_DAYS)

    async with sm() as session:
        now_naive = datetime.now(timezone.utc).replace(tzinfo=None)

        # TTL: expire stale pending za isti gap
        cutoff = now_naive - timedelta(days=ttl_days)
        stale = await session.execute(
            select(AiDecision).where(
                AiDecision.decision_type == "content_gap",
                AiDecision.status == "pending",
                AiDecision.created_at < cutoff,
            )
        )
        for dec in stale.scalars().all():
            dec.status = "expired"

        # Dnevni cap: broj novih predloga danas za OVAJ bot
        start_of_day = now_naive.replace(hour=0, minute=0, second=0, microsecond=0)
        today = await session.execute(
            select(AiDecision).where(
                AiDecision.decision_type == "content_gap",
                AiDecision.details.contains(f'"source_bot_id": "{bot_id}"'),
                AiDecision.created_at >= start_of_day,
            )
        )
        today_count = len(today.scalars().all())
        if today_count >= max_per_day:
            logger.info("Daily cap reached for %s (%d)", bot_id, today_count)
            return None

        await session.commit()

    try:
        decision_id = await save_decision(db_cfg, {
            "decision_type": "content_gap",
            "status": "pending",
            "summary": proposal.summary,
            "escalated_to": "godfather",
            "risk_level": "info",
            "details": {
                "gap_type": proposal.gap_type,
                **proposal.suggestion,
                "source_bot_id": bot_id,
                "repeat_count": 1,
            },
            "solution": proposal.suggestion,
            "gap_key": gap_key,
        })
    except IntegrityError:
        # Parcijalni unikatan indeks (pending) je odbio upis: identican predlog
        # je istovremeno upisan od strane druge transakcije → samo bump.
        logger.info("Dedup race for %s (%s), bumping existing", bot_id, gap_key)
        decision_id = None

    if decision_id is not None:
        await evaluate_and_autoapply(bot_id, decision_id, db_cfg)
        return decision_id

    await _bump_existing(db_cfg, gap_key)
    return None
