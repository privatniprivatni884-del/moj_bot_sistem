"""Periodični zadaci father bota: feature-request pull i migracija `event_key`.

Izdvojeno iz `src/bot/father.py` da taj fajl ostane ispod limita od 400 linija
(kućni red). Funkcije koje testovi patch-uju na fasadnom modulu
(`get_sessionmaker`, `get_engine`) učitavaju se **lenjo iz fasade**
(`src.bot.father`), da bi `patch("src.bot.father.get_sessionmaker", ...)` i
dalje važio.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from aiohttp import web
from sqlalchemy import select, text

from src.models.father import FATHER_SCHEMA, BotRegistry
from src.services.father_feature_requests import upsert_feature_request

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

FEATURE_REQUEST_PULL_INTERVAL = 3600


async def _migrate_event_key_unique(conn) -> None:
    constraint_name = "uq_bot_events_bot_id_event_key"
    exists = await conn.scalar(
        text(
            "SELECT 1 FROM pg_constraint c"
            " JOIN pg_namespace n ON n.oid = c.connamespace"
            " WHERE n.nspname = :schema AND c.conname = :name"
        ),
        {"schema": FATHER_SCHEMA, "name": constraint_name},
    )
    if exists:
        return
    await conn.execute(
        text(
            f"DELETE FROM {FATHER_SCHEMA}.bot_events a"
            f" USING {FATHER_SCHEMA}.bot_events b"
            " WHERE a.event_key IS NOT NULL"
            " AND b.event_key IS NOT NULL"
            " AND a.bot_id = b.bot_id"
            " AND a.event_key = b.event_key"
            " AND a.id > b.id"
        )
    )
    await conn.execute(
        text(
            f"ALTER TABLE {FATHER_SCHEMA}.bot_events"
            f" ADD CONSTRAINT {constraint_name} UNIQUE (bot_id, event_key)"
        )
    )


async def _collect_feature_requests(
    bot_registrations: list,
    sm: async_sessionmaker[AsyncSession],
    preparer=None,
) -> list[dict]:
    from src.father.validation import is_valid_bot_id

    collected = []
    for bot in bot_registrations:
        if not bot.is_active:
            continue
        if not is_valid_bot_id(bot.bot_id):
            logger.warning("Skipping invalid bot_id during feature pull: %r", bot.bot_id)
            continue
        try:
            schema = bot.bot_id.replace("-", "_")
            quoted = preparer.quote_schema(schema) if preparer else schema
            async with sm() as session:
                await session.execute(text(f"SET search_path TO {quoted}"))
                result = await session.execute(
                    text("SELECT * FROM feature_requests WHERE is_sent_to_father = FALSE")
                )
                rows = result.mappings().all()
                for row in rows:
                    collected.append(
                        {
                            "child_bot_id": bot.bot_id,
                            "request_type": row["request_type"],
                            "description": row["description"],
                            "created_at": row.get("created_at"),
                        }
                    )
                    await session.execute(
                        text("UPDATE feature_requests SET is_sent_to_father = TRUE WHERE id = :id"),
                        {"id": row["id"]},
                    )
                await session.commit()
        except Exception:
            logger.exception("Failed to collect feature requests from %s", bot.bot_id)
    return collected


async def _feature_request_pull_loop(app: web.Application) -> None:
    from src.bot import father as _facade

    while True:
        try:
            await asyncio.sleep(FEATURE_REQUEST_PULL_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            sm = _facade.get_sessionmaker(db_cfg)

            async with sm() as session:
                result = await session.execute(
                    select(BotRegistry).where(BotRegistry.is_active.is_(True))
                )
                bots = result.scalars().all()

            requests = await _collect_feature_requests(
                bots,
                sm,
                preparer=_facade.get_engine(db_cfg).dialect.identifier_preparer,
            )
            async with sm() as session:
                for req in requests:
                    await upsert_feature_request(
                        session=session,
                        child_bot_id=req["child_bot_id"],
                        request_type=req["request_type"],
                        description=req["description"],
                        created_at=req.get("created_at"),
                    )
                await session.commit()
            if requests:
                logger.info(
                    "Feature request pull: %d requests from %d bots",
                    len(requests),
                    len(bots),
                )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Feature request pull loop failed")
