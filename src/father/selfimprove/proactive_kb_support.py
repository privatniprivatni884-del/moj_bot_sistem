"""Proactive KB support: env config, owner resolution, similarity and merge helpers."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.father.selfimprove.answer_generators import AnswerResult
from src.father.selfimprove.normalize import normalize_question
from src.models.child import KnowledgeBase, Owner
from src.models.father import BotRegistry


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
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


def _get_auto_threshold() -> float:
    return float(os.environ.get("PROACTIVE_KB_AUTO_THRESHOLD", "0.7"))


def _get_review_threshold() -> float:
    return float(os.environ.get("PROACTIVE_KB_REVIEW_THRESHOLD", "0.4"))


def _quality_gates_enabled() -> bool:
    return os.environ.get("PROACTIVE_KB_QUALITY_GATES", "false").lower() == "true"


def _get_completeness_min_words() -> int:
    return int(os.environ.get("PROACTIVE_KB_COMPLETENESS_MIN_WORDS", "20"))


def _get_consistency_threshold() -> float:
    return float(os.environ.get("PROACTIVE_KB_CONSISTENCY_THRESHOLD", "0.9"))


def _get_min_words() -> int:
    return int(os.environ.get("PROACTIVE_KB_MIN_WORDS", "15"))


def _get_max_words() -> int:
    return int(os.environ.get("PROACTIVE_KB_MAX_WORDS", "500"))


def _get_intent_alignment_threshold() -> float:
    return float(os.environ.get("PROACTIVE_KB_INTENT_ALIGNMENT", "0.8"))


def _normalize_question_tokenized(text: str) -> set[str]:
    """Normalize question and return set of word tokens for similarity comparison."""
    normalized = normalize_question(text)
    words = re.findall(r"[a-zšđčćž0-9]+", normalized)
    return set(words)


async def _get_owner_id(bot_id: str, session) -> int | None:
    """Get owner_id for a bot_id by querying BotRegistry, or fall back to first Owner."""
    registry = (await session.execute(
        select(BotRegistry).where(BotRegistry.bot_id == bot_id)
    )).scalar_one_or_none()
    if registry:
        owner = (await session.execute(
            select(Owner).where(Owner.telegram_id == registry.owner_telegram_id)
        )).scalar_one_or_none()
        if owner:
            return owner.id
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
