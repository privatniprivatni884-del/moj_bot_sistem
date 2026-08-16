from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.crews.father.db import save_decision
from src.database import get_sessionmaker
from src.father.selfimprove.detect import GapProposal
from src.models.father import AiDecision

logger = logging.getLogger(__name__)

MAX_PROPOSALS_PER_BOT_DAY = 5
PROPOSAL_TTL_DAYS = 7


def _gap_key(proposal: GapProposal) -> str:
    name = proposal.suggestion.get("name") or proposal.suggestion.get("question") or ""
    return f"{proposal.gap_type}:{name}"


async def create_or_bump_proposal(db_cfg: DatabaseConfig, bot_id: str, proposal: GapProposal) -> int | None:
    sm = get_sessionmaker(db_cfg)
    gap_key = _gap_key(proposal)

    async with sm() as session:
        now_naive = datetime.now(timezone.utc).replace(tzinfo=None)

        # TTL: expire stale pending za isti gap
        cutoff = now_naive - timedelta(days=PROPOSAL_TTL_DAYS)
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
        if today_count >= MAX_PROPOSALS_PER_BOT_DAY:
            logger.info("Daily cap reached for %s (%d)", bot_id, today_count)
            return None

        # Dedup: postoji li pending content_gap sa istim kljucem za OVAJ bot?
        all_gaps = await session.execute(
            select(AiDecision).where(
                AiDecision.decision_type == "content_gap",
                AiDecision.status == "pending",
            )
        )
        for dec in all_gaps.scalars().all():
            details = json.loads(dec.details or "{}")
            if details.get("source_bot_id") != bot_id:
                continue
            if f"{details.get('gap_type')}:{details.get('name') or details.get('question') or ''}" == gap_key:
                details["repeat_count"] = int(details.get("repeat_count", 1)) + 1
                dec.details = json.dumps(details)
                await session.commit()
                return None

        await session.commit()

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
    })
    return decision_id
