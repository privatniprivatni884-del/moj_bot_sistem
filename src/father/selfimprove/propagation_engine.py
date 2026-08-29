"""Propagate validated KB answers across same-template bots."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.conflict_resolver import resolve_answers
from src.father.selfimprove.normalize import normalize_for_counter
from src.father.selfimprove.template_versioning import is_compatible
from src.models.child import KnowledgeBase, Owner
from src.models.father import BotRegistry, CrossBotConflict, CrossBotKBEntry

logger = logging.getLogger(__name__)

__all__ = ["propagate_kb_answer", "_question_hash", "_collect_conflicting_answers", "_target_bots"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


def _batch_limit() -> int:
    return int(os.environ.get("CROSS_BOT_BATCH_LIMIT", "50"))


def _question_hash(question: str) -> str:
    return hashlib.sha256(question.lower().strip().encode("utf-8")).hexdigest()


async def _target_bots(template: str, exclude_bot_id: str, session):
    return (
        (
            await session.execute(
                select(BotRegistry)
                .where(
                    BotRegistry.template == template,
                    BotRegistry.is_active.is_(True),
                    BotRegistry.bot_id != exclude_bot_id,
                )
                .limit(_batch_limit())
            )
        )
        .scalars()
        .all()
    )


async def _collect_conflicting_answers(template: str, question_hash: str, session) -> list[dict]:
    """Return differing answers already recorded for this question in the template."""
    entries = (
        (
            await session.execute(
                select(CrossBotKBEntry).where(
                    CrossBotKBEntry.template == template,
                    CrossBotKBEntry.question_hash == question_hash,
                )
            )
        )
        .scalars()
        .all()
    )
    grouped: dict = {}
    for e in entries:
        grouped.setdefault(e.answer_text, {"answer": e.answer_text, "appointments": 0})
    return list(grouped.values())


async def propagate_kb_answer(
    source_bot_id: str,
    template: str,
    question: str,
    answer: str,
    intent: str,
    language: str,
    db_cfg: DatabaseConfig,
) -> dict:
    """Propagate a validated KB answer to all same-template opted-in bots.

    Returns {"propagated_to": [...], "skipped": [...], "conflict": bool}
    """
    if not _env_bool("CROSS_BOT_ENABLED"):
        return {"propagated_to": [], "skipped": [], "conflict": False}

    q_hash = _question_hash(question)
    sm = get_sessionmaker(db_cfg)
    propagated: list[str] = []
    skipped: list[str] = []
    conflict = False

    async with sm() as session:
        # record source entry
        existing_entry = (
            await session.execute(
                select(CrossBotKBEntry).where(
                    CrossBotKBEntry.template == template,
                    CrossBotKBEntry.question_hash == q_hash,
                )
            )
        ).scalar_one_or_none()
        if existing_entry is None:
            session.add(
                CrossBotKBEntry(
                    template=template,
                    question_hash=q_hash,
                    question_text=question,
                    answer_text=answer,
                    intent=intent,
                    language=language,
                    source_bot_id=source_bot_id,
                    propagated_at=datetime.now(timezone.utc),
                )
            )

        # conflict check against recorded answers (excluding the new answer)
        existing_answers = await _collect_conflicting_answers(template, q_hash, session)
        # Filter out the answer we're propagating to avoid self-conflict
        other_answers = [a for a in existing_answers if a["answer"] != answer]
        if other_answers:
            # Add the new answer to the list for resolution
            all_answers = other_answers + [{"answer": answer, "appointments": 0}]
            resolved = resolve_answers(all_answers)
            if resolved["resolution"] == "pending":
                conflict = True
                session.add(
                    CrossBotConflict(
                        template=template,
                        question_hash=q_hash,
                        question_text=question,
                        conflicting_answers=json.dumps([a["answer"] for a in all_answers]),
                        resolution="pending",
                    )
                )

        targets = await _target_bots(template, source_bot_id, session)
        for reg in targets:
            # opt-out gate
            if not reg.cross_learning_enabled:
                skipped.append(reg.bot_id)
                continue
            # template compatibility gate
            if not is_compatible(None, reg.template):
                skipped.append(reg.bot_id)
                continue
            # find owner for bot
            owner = (
                await session.execute(
                    select(Owner).where(Owner.telegram_id == reg.owner_telegram_id)
                )
            ).scalar_one_or_none()
            if not owner:
                skipped.append(reg.bot_id)
                continue
            # duplicate check: same normalized question group already answered
            nkey = normalize_for_counter(question, intent, language)
            dup = (
                (
                    await session.execute(
                        select(KnowledgeBase).where(
                            KnowledgeBase.owner_id == owner.id,
                            KnowledgeBase.answered.is_(True),
                        )
                    )
                )
                .scalars()
                .all()
            )
            exists = any(normalize_for_counter(kb.question, intent, language) == nkey for kb in dup)
            if exists:
                skipped.append(reg.bot_id)
                continue

            session.add(
                KnowledgeBase(
                    owner_id=owner.id,
                    question=question,
                    answer=answer,
                    answered=True,
                    cross_bot_source=True,
                    source_template=template,
                    source_bot_id=source_bot_id,
                )
            )
            propagated.append(reg.bot_id)

        await session.commit()
    return {"propagated_to": propagated, "skipped": skipped, "conflict": conflict}
