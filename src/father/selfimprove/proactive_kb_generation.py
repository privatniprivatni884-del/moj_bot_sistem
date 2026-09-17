"""Proactive KB answer generation and business context assembly."""

from __future__ import annotations

import logging

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.answer_generators import AnswerResult, get_generator
from src.father.selfimprove.proactive_kb_support import (
    _get_owner_by_bot_id,
    _get_strategy,
)
from src.models.child import Location, ScheduleOverride, Service
from src.models.father import FATHER_SCHEMA

logger = logging.getLogger(__name__)


async def _get_business_context(bot_id: str, db_cfg: DatabaseConfig | None = None) -> str:
    """Fetch business context for bot (services, locations, schedule)."""
    if db_cfg is None:
        from src.config import load_config
        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host, port=default_cfg.database.port,
            user=default_cfg.database.user, password=default_cfg.database.password,
            database=default_cfg.database.database, db_schema=FATHER_SCHEMA,
        )
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        owner = await _get_owner_by_bot_id(bot_id, session)
        if not owner:
            return ""
        services = (await session.execute(select(Service).where(Service.owner_id == owner.id))).scalars().all()
        locations = (await session.execute(select(Location).where(Location.owner_id == owner.id))).scalars().all()
        schedule = (await session.execute(select(ScheduleOverride).where(ScheduleOverride.owner_id == owner.id))).scalars().all()

        parts = []
        if services:
            parts.append("Usluge: " + ", ".join(f"{s.name} {s.price} RSD {s.duration_minutes}min" for s in services))
        if locations:
            parts.append("Lokacija: " + ", ".join(f"{loc.address}" for loc in locations))
        if schedule:
            parts.append("Radno vreme: " + ", ".join(f"{s.override_date} {s.start_time}-{s.end_time}" for s in schedule))
        return "\n".join(parts)


async def generate_answer(
    question: str, intent: str, business_context: str, strategy: str | None = None
) -> str | None:
    """Generate answer using strategy pipeline."""
    if strategy is None:
        strategy = _get_strategy()

    for s in strategy.split(","):
        s = s.strip()
        if not s:
            continue
        gen = get_generator(s)
        try:
            if hasattr(gen, 'agenerate'):
                result = await gen.agenerate(question, intent, business_context)
            else:
                result = gen.generate(question, intent, business_context)
            if result and result.answer:
                return result.answer
        except Exception as e:
            logger.warning("Generator %s failed: %s", s, e)
            continue
    return None


def strategy_for_item(item) -> str:
    return _get_strategy()


async def generate_answer_result(
    question: str, intent: str, business_context: str, strategy: str | None = None
) -> AnswerResult:
    """Generate answer using strategy pipeline, returning AnswerResult."""
    if strategy is None:
        strategy = _get_strategy()
    for s in strategy.split(","):
        s = s.strip()
        if not s:
            continue
        gen = get_generator(s)
        try:
            if hasattr(gen, 'agenerate'):
                result = await gen.agenerate(question, intent, business_context)
            else:
                result = gen.generate(question, intent, business_context)
            if result and result.answer:
                return result
        except Exception as e:
            logger.warning("Generator %s failed: %s", s, e)
            continue
    return AnswerResult(answer=None, confidence=0.0, source="empty", metadata={})
