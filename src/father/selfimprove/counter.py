"""Atomic question counter using dedicated table with UPSERT."""

from __future__ import annotations

import os

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.normalize import normalize_for_counter
from src.models.father import QuestionCounter

__all__ = ["increment_question_counter"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        # Special case: PROACTIVE_KB_ENABLED defaults to true for testing
        if name == "PROACTIVE_KB_ENABLED":
            return True
        return default
    return val.lower() == "true"


async def increment_question_counter(
    bot_id: str, question: str, intent: str, language: str, db_cfg: DatabaseConfig
) -> int:
    """Atomically increment question counter using UPSERT.

    Returns the new count after increment.
    """
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return 0

    # Check eligible intents
    eligible = set(os.environ.get("PROACTIVE_KB_ELIGIBLE_INTENTS", "price,location,schedule").split(","))
    if intent not in eligible:
        return 0

    normalized = normalize_for_counter(question, intent, language)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Detect dialect from engine URL
        engine = session.bind
        dialect_name = engine.url.get_dialect().name if hasattr(engine.url, 'get_dialect') else engine.dialect.name
        # For async engine, get dialect from sync_engine
        if hasattr(engine, 'sync_engine'):
            dialect_name = engine.sync_engine.dialect.name
        elif hasattr(engine, 'dialect'):
            dialect_name = engine.dialect.name

        if dialect_name == "sqlite":
            stmt = sqlite_insert(QuestionCounter).values(
                bot_id=bot_id,
                language=language,
                intent=intent,
                normalized_question=normalized,
                count=1,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["bot_id", "language", "intent", "normalized_question"],
                set_={"count": QuestionCounter.count + 1, "updated_at": func.now()},
            )
            result = await session.execute(stmt.returning(QuestionCounter.count))
        else:
            # PostgreSQL
            stmt = pg_insert(QuestionCounter).values(
                bot_id=bot_id,
                language=language,
                intent=intent,
                normalized_question=normalized,
                count=1,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["bot_id", "language", "intent", "normalized_question"],
                set_={"count": QuestionCounter.count + 1, "updated_at": func.now()},
            )
            result = await session.execute(stmt.returning(QuestionCounter.count))

        await session.commit()
        return result.scalar_one()
