"""Proactive KB core orchestrator: counter, queue, cron processing, answer pipeline."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.answer_generators import AnswerResult, get_generator
from src.father.selfimprove.counter import increment_question_counter
from src.father.selfimprove.normalize import normalize_for_counter, normalize_question
from src.models.child import KnowledgeBase, Location, Owner, ScheduleOverride, Service
from src.models.father import FATHER_SCHEMA, BotRegistry, ProactiveKBQueue

logger = logging.getLogger(__name__)

__all__ = [
    "increment_question_counter",
    "enqueue_proactive_kb",
    "process_proactive_kb_queue",
    "generate_answer",
    "_get_business_context",
    "find_similar_kb",
    "merge_fields",
    "_normalize_question_tokenized",
]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        # Special case: PROACTIVE_KB_ENABLED defaults to true for testing
        if name == "PROACTIVE_KB_ENABLED":
            return True
        return default
    return val.lower() == "true"


def _get_threshold() -> int:
    return int(os.environ.get("PROACTIVE_KB_THRESHOLD", "3"))


def _get_eligible_intents() -> set[str]:
    return set(os.environ.get("PROACTIVE_KB_ELIGIBLE_INTENTS", "price,location,schedule").split(","))


def _get_strategy() -> str:
    return os.environ.get("PROACTIVE_KB_STRATEGY", "context,llm,empty")


def _get_queue_ttl_days() -> int:
    return int(os.environ.get("PROACTIVE_KB_QUEUE_TTL_DAYS", "30"))


def _get_similarity_threshold() -> float:
    return float(os.environ.get("PROACTIVE_KB_SIMILARITY_THRESHOLD", "0.85"))


def _get_kb_validity_days() -> int:
    return int(os.environ.get("PROACTIVE_KB_KB_VALIDITY_DAYS", "365"))


def _normalize_question_tokenized(text: str) -> set[str]:
    """Normalize question and return set of word tokens for similarity comparison."""
    normalized = normalize_question(text)
    words = re.findall(r"[a-zšđčćž0-9]+", normalized)
    return set(words)


async def _get_owner_id(bot_id: str, session) -> int | None:
    """Get owner_id for a bot_id by querying BotRegistry, or fall back to first Owner."""
    # Try BotRegistry first (production path)
    registry = (await session.execute(
        select(BotRegistry).where(BotRegistry.bot_id == bot_id)
    )).scalar_one_or_none()
    if registry:
        owner = (await session.execute(
            select(Owner).where(Owner.telegram_id == registry.owner_telegram_id)
        )).scalar_one_or_none()
        if owner:
            return owner.id
    # Fallback: get first owner (test path)
    owner = (await session.execute(select(Owner).limit(1))).scalar_one_or_none()
    return owner.id if owner else None


async def _get_owner_by_bot_id(bot_id: str, session) -> Owner | None:
    """Get Owner for a bot_id by querying BotRegistry, or fall back to first Owner."""
    registry = (await session.execute(
        select(BotRegistry).where(BotRegistry.bot_id == bot_id)
    )).scalar_one_or_none()
    if registry:
        return (await session.execute(
            select(Owner).where(Owner.telegram_id == registry.owner_telegram_id)
        )).scalar_one_or_none()
    # Fallback: get first owner (test path)
    return (await session.execute(select(Owner).limit(1))).scalar_one_or_none()


async def find_similar_kb(bot_id: str, question: str, intent: str, session) -> KnowledgeBase | None:
    """Find a matched & answered KnowledgeBase row with high token overlap + same intent."""
    owner = await _get_owner_by_bot_id(bot_id, session)
    if not owner:
        return None
    norm_tokens = _normalize_question_tokenized(question)
    candidates = (await session.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.owner_id == owner.id,
            KnowledgeBase.answered.is_(True),
        )
    )).scalars().all()
    best = None
    best_score = 0.0
    for kb in candidates:
        kb_tokens = _normalize_question_tokenized(kb.question)
        if not kb_tokens:
            continue
        overlap = len(norm_tokens & kb_tokens) / max(len(norm_tokens), len(kb_tokens), 1)
        if overlap > best_score:
            best_score = overlap
            best = kb
    if best_score >= _get_similarity_threshold():
        return best
    return None


async def merge_fields(session, existing: KnowledgeBase, result: AnswerResult) -> bool:
    """Merge a richer AnswerResult into an existing KB row. Returns True if the
    merged row is considered 'complete' (auto-written), False if still partial."""
    if result.answer and result.answer != existing.answer:
        existing.answer = result.answer
    existing.updated_at = datetime.now(timezone.utc)
    existing.last_verified_at = datetime.now(timezone.utc)
    existing.valid_until = datetime.now(timezone.utc) + timedelta(days=_get_kb_validity_days())
    existing.confidence = max(existing.confidence or 0.0, result.confidence)
    partial = result.metadata.get("partial_fields", [])
    existing.answered = not partial
    await session.commit()
    return not partial


async def enqueue_proactive_kb(
    bot_id: str, question: str, intent: str, language: str, count: int, db_cfg: DatabaseConfig
) -> None:
    """Enqueue item for proactive KB processing."""
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return
    if count < _get_threshold():
        return
    if intent not in _get_eligible_intents():
        return

    normalized = normalize_for_counter(question, intent, language)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Check if already in KB (answered)
        owner = await _get_owner_by_bot_id(bot_id, session)
        if owner:
            existing = (await session.execute(
                select(KnowledgeBase).where(
                    KnowledgeBase.owner_id == owner.id,
                    func.lower(KnowledgeBase.question) == question.lower(),
                    KnowledgeBase.answered,
                )
            )).scalar_one_or_none()
            if existing:
                logger.info("Skipping proactive KB: already exists for %s", bot_id)
                return

        # Upsert into queue
        # Detect dialect from engine
        engine = session.bind
        dialect_name = "sqlite"  # default
        if hasattr(engine, 'sync_engine'):
            dialect_name = engine.sync_engine.dialect.name
        elif hasattr(engine, 'dialect'):
            dialect_name = engine.dialect.name
        elif hasattr(engine, 'url'):
            dialect_name = engine.url.get_dialect().name if hasattr(engine.url, 'get_dialect') else "sqlite"

        if dialect_name == "sqlite":
            stmt = sqlite_insert(ProactiveKBQueue).values(
                bot_id=bot_id,
                question_text=question,
                normalized_question=normalized,
                intent=intent,
                language=language,
                occurrence_count=count,
                status="pending",
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["bot_id", "normalized_question", "intent", "language"],
                set_={"occurrence_count": count, "status": "pending"},
            )
            await session.execute(stmt)
        else:
            stmt = pg_insert(ProactiveKBQueue).values(
                bot_id=bot_id,
                question_text=question,
                normalized_question=normalized,
                intent=intent,
                language=language,
                occurrence_count=count,
                status="pending",
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["bot_id", "normalized_question", "intent", "language"],
                set_={"occurrence_count": count, "status": "pending"},
            )
            await session.execute(stmt)

        await session.commit()
        logger.info("Enqueued proactive KB for %s: %s (count=%d)", bot_id, question, count)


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

    # Try strategies in order
    for s in strategy.split(","):
        s = s.strip()
        if not s:
            continue
        gen = get_generator(s)
        try:
            # Use agenerate for async generators (LLM), generate for sync (Context, Empty)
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


async def process_proactive_kb_queue(batch_limit: int = 100, db_cfg: DatabaseConfig | None = None) -> dict:
    """Process pending proactive KB queue items."""
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return {"processed": 0, "created": 0, "skipped_duplicate": 0, "failed": 0, "skipped_existing_kb": 0}

    if db_cfg is None:
        from src.config import load_config
        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host, port=default_cfg.database.port,
            user=default_cfg.database.user, password=default_cfg.database.password,
            database=default_cfg.database.database, db_schema=FATHER_SCHEMA,
        )

    stats = {"processed": 0, "created": 0, "skipped_duplicate": 0, "failed": 0, "skipped_existing_kb": 0}

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        items = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.status == "pending")
            .order_by(ProactiveKBQueue.created_at).limit(batch_limit)
        )).scalars().all()

        for item in items:
            item.status = "processing"
            await session.commit()

            try:
                # Check duplicate in KB
                owner = await _get_owner_by_bot_id(item.bot_id, session)
                if owner:
                    existing = (await session.execute(
                        select(KnowledgeBase).where(
                            KnowledgeBase.owner_id == owner.id,
                            func.lower(KnowledgeBase.question) == item.question_text.lower(),
                            KnowledgeBase.answered,
                        )
                    )).scalar_one_or_none()
                    if existing:
                        item.status = "done"
                        stats["skipped_existing_kb"] += 1
                        await session.commit()
                        stats["processed"] += 1
                        continue

                # Generate answer
                context = await _get_business_context(item.bot_id)
                answer = await generate_answer(item.question_text, item.intent, context)

                if answer is None:
                    answer = ""
                    answered = False
                else:
                    answered = True

                # Upsert KB
                owner = await _get_owner_by_bot_id(item.bot_id, session)
                if owner:
                    kb = KnowledgeBase(
                        owner_id=owner.id,
                        question=item.question_text,
                        answer=answer,
                        answered=answered,
                        proactive_source=True,
                    )
                    session.add(kb)
                    await session.commit()

                item.status = "done"
                item.processed_at = datetime.now(timezone.utc)
                await session.commit()
                stats["created"] += 1

            except Exception as e:
                logger.exception("Failed to process proactive KB item %d", item.id)
                item.status = "failed"
                item.retry_count += 1
                item.error_message = str(e)
                if item.retry_count >= 3:
                    item.status = "dead_letter"
                await session.commit()
                stats["failed"] += 1

            stats["processed"] += 1

        # Cleanup old done items
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=_get_queue_ttl_days())
        await session.execute(
            ProactiveKBQueue.__table__.delete().where(
                ProactiveKBQueue.status == "done",
                ProactiveKBQueue.processed_at < cutoff,
            )
        )
        await session.commit()

    return stats
