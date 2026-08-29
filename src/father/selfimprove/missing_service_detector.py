"""Detect services clients request but no bot in a template offers."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.normalize import normalize_question
from src.models.child import Owner, Service
from src.models.father import (
    FATHER_SCHEMA,
    BotRegistry,
    MissingServiceCandidate,
    QuestionLog,
)

logger = logging.getLogger(__name__)

__all__ = ["extract_service_request", "detect_missing_services", "_service_exists_in_template"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


def _min_requests() -> int:
    return int(os.environ.get("CROSS_BOT_MIN_REQUESTS_MISSING", "5"))


# Common price-question patterns ending with a single service name token
_PRICE_RE = re.compile(
    r"koliko ko(?:š|st)a(?:ju|sta)?\s+(?:košta|kosta)?\s*([a-zđščćž]+)",
    re.IGNORECASE,
)


def extract_service_request(intent: str, question_text: str) -> str | None:
    """Extract a normalized service-name token from a price-intent question.

    Returns the raw (not normalized) matching token, or None if not a
    price question with a single service token.
    """
    if intent != "price":
        return None
    m = _PRICE_RE.search(question_text or "")
    if not m:
        return None
    return m.group(1)


async def _service_exists_in_template(template: str, name: str, session) -> bool:
    """Return True if any bot in the template already offers the service."""
    name_lower = name.lower()
    owners = (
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
    for reg in owners:
        service = (
            (
                await session.execute(
                    select(Service)
                    .join(Owner, Service.owner_id == Owner.id)
                    .where(
                        Owner.telegram_id == reg.owner_telegram_id,
                        Service.name.ilike(f"%{name_lower}%"),
                        Service.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .first()
        )
        if service:
            return True
    return False


async def _find_existing_candidate(template: str, normalized: str, session):
    return (
        await session.execute(
            select(MissingServiceCandidate).where(
                MissingServiceCandidate.template == template,
                MissingServiceCandidate.normalized_name == normalized,
            )
        )
    ).scalar_one_or_none()


async def detect_missing_services(
    template: str, window_days: int = 30, db_cfg: DatabaseConfig | None = None
) -> list[MissingServiceCandidate]:
    """Mine QuestionLog for service names clients ask about but no bot offers."""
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

    min_req = _min_requests()
    cutoff = datetime.now(timezone.utc) - timedelta(days=window_days)
    results: list[MissingServiceCandidate] = []
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # All bots of template
        regs = (
            (
                await session.execute(
                    select(BotRegistry).where(
                        BotRegistry.template == template,
                        BotRegistry.is_active.is_(True),
                        BotRegistry.cross_learning_enabled.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        bot_ids = {r.bot_id for r in regs}
        if not bot_ids:
            return results

        # Aggregate price-intent questions across those bots
        questions = (
            await session.execute(
                select(QuestionLog.bot_id, QuestionLog.question_text).where(
                    QuestionLog.bot_id.in_(bot_ids),
                    QuestionLog.detected_intent == "price",
                    QuestionLog.created_at >= cutoff,
                )
            )
        ).all()

        # group by extracted service token, count requests + unique bots
        grouped: dict[str, dict] = {}
        for bot_id, text in questions:
            token = extract_service_request("price", text)
            if not token:
                continue
            key = normalize_question(token)
            entry = grouped.setdefault(key, {"name": token, "count": 0, "bots": set()})
            entry["count"] += 1
            entry["bots"].add(bot_id)

        for normalized, entry in grouped.items():
            if entry["count"] < min_req:
                continue
            if len(entry["bots"]) < 2:
                continue
            if await _service_exists_in_template(template, entry["name"], session):
                continue
            existing = await _find_existing_candidate(template, normalized, session)
            if existing:
                existing.request_count = entry["count"]
                existing.unique_bots = len(entry["bots"])
                results.append(existing)
            else:
                cand = MissingServiceCandidate(
                    template=template,
                    normalized_name=normalized,
                    service_name=entry["name"],
                    request_count=entry["count"],
                    unique_bots=len(entry["bots"]),
                    status="candidate",
                )
                session.add(cand)
                results.append(cand)
        await session.commit()
    return results
