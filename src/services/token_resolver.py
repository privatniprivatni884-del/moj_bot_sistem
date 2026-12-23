"""Token resolver — DB-first izvor šifrovanih bot tokena (F1.1).

Spec: docs/superpowers/specs/2026-12-22-token-db-first-design.md (A1/GR-1).

Dizajn napomene:
- DGR-48: sync wrapper koristi SVLASTI engine+loop po pozivu (nema deljenog
  sessionmaker keša), pa engine nikad ne vezuje strano event-okruženje.
- DGR-12: eksplicitan izbor kolone (nikad ``SELECT *``).
- Svaka DB greška -> ``None`` + WARNING: fallback lanac (env > DB > toml)
  se nikad ne lomi ovom putanjom.
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig, load_config
from src.models.father import BotRegistry

logger = logging.getLogger(__name__)


async def fetch_token_encrypted_from_db(
    bot_id: str, db_cfg: DatabaseConfig
) -> str | None:
    """Vraća ``token_encrypted`` (hex) za ``bot_id`` iz ``father.bot_registry``.

    ``None`` ako red ne postoji (review focus #4: nema izuzetka za 0 redova).
    Novi engine po pozivu — bezbedno izbio kog god event loop-a.
    """
    engine = create_async_engine(db_cfg.url)
    try:
        sm = async_sessionmaker(engine, expire_on_commit=False)
        async with sm() as session:
            return (
                await session.execute(
                    select(BotRegistry.token_encrypted).where(
                        BotRegistry.bot_id == bot_id
                    )
                )
            ).scalar_one_or_none()
    finally:
        await engine.dispose()


def resolve_token_encrypted_sync(bot_id: str) -> str | None:
    """Sync wrapper za pozivače van glavnog loop-a (build_app, F1.2).

    Ugovor prioriteta (env > DB > toml) živi u build_app-u; ova funkcija
    vraća DB šifrat ili ``None``. DB greška -> WARNING + ``None`` (ne raise).
    """
    try:
        db_cfg = load_config("config").database
        return asyncio.run(fetch_token_encrypted_from_db(bot_id, db_cfg))
    except Exception as exc:
        logger.warning(
            "Token resolver: DB nedostupna za bot_id=%s (%s) — fallback lanac",
            bot_id,
            exc,
        )
        return None
