"""Aggregate QuestionLog across bots of a template into CrossBotPattern."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.normalize import normalize_for_counter
from src.models.father import FATHER_SCHEMA, BotRegistry, CrossBotPattern, QuestionLog

logger = logging.getLogger(__name__)

__all__ = ["mine_patterns", "_aggregate_questions"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


def _min_occurrences() -> int:
    return int(os.environ.get("CROSS_BOT_MIN_OCCURRENCES", "3"))


def _min_bots() -> int:
    return int(os.environ.get("CROSS_BOT_MIN_BOTS", "2"))


def _aggregate_questions(rows, min_occurrences: int = 3, min_bots: int = 2) -> dict:
    """Group (bot_id, question, intent, language) tuples by normalized key."""
    grouped: dict[str, dict] = {}
    for bot_id, question, intent, language in rows:
        key = normalize_for_counter(question, intent, language)
        entry = grouped.setdefault(key, {"count": 0, "bots": set(), "intent": intent})
        entry["count"] += 1
        entry["bots"].add(bot_id)

    return {
        key: entry
        for key, entry in grouped.items()
        if entry["count"] >= min_occurrences and len(entry["bots"]) >= min_bots
    }


async def mine_patterns(
    template: str, window_days: int = 7, db_cfg: DatabaseConfig | None = None
) -> list[CrossBotPattern]:
    """Mine QuestionLog across active same-template bots into CrossBotPattern."""
    if not _env_bool("CROSS_BOT_ENABLED"):
        return []
    if db_cfg is None:
        from src.config import load_config

        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host,
            port=default_cfg.database.port,
            user=default_cfg.database.user,
            password=default_cfg.database.password,
            database=default_cfg.database.database,
            db_schema=FATHER_SCHEMA,
        )

    min_occ = _min_occurrences()
    min_bots = _min_bots()
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    out: list[CrossBotPattern] = []

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        regs = (
            (
                await session.execute(
                    select(BotRegistry).where(
                        BotRegistry.template == template,
                        BotRegistry.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        bot_ids = {r.bot_id for r in regs}
        if not bot_ids:
            return out

        rows = (
            await session.execute(
                select(
                    QuestionLog.bot_id,
                    QuestionLog.question_text,
                    QuestionLog.detected_intent,
                    QuestionLog.language,
                ).where(
                    QuestionLog.bot_id.in_(bot_ids),
                    QuestionLog.created_at >= cutoff,
                )
            )
        ).all()

        agg = _aggregate_questions(rows, min_occurrences=min_occ, min_bots=min_bots)
        for key, entry in agg.items():
            _, intent, _norm = key.split(":", 2)
            existing = (
                await session.execute(
                    select(CrossBotPattern).where(
                        CrossBotPattern.template == template,
                        CrossBotPattern.normalized_question == _norm,
                    )
                )
            ).scalar_one_or_none()
            if existing:
                existing.occurrence_count = entry["count"]
                existing.unique_bots = len(entry["bots"])
                existing.last_seen = datetime.now(timezone.utc)
                out.append(existing)
            else:
                pat = CrossBotPattern(
                    template=template,
                    intent=intent,
                    normalized_question=_norm,
                    occurrence_count=entry["count"],
                    unique_bots=len(entry["bots"]),
                    last_seen=datetime.now(timezone.utc),
                )
                session.add(pat)
                out.append(pat)
        await session.commit()
    return out
