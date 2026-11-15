"""Helperi za pristup father_registry i bot_registry (api_bots)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.models.father.utils import FATHER_SCHEMA

logger = logging.getLogger(__name__)

# Re-export for convenience in tests
__all__ = [
    "BotNotFoundError",
    "RegistryUnavailableError",
    "FatherRef",
    "_resolve_schema",
    "_active_fathers",
    "_find_bot_father",
]

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


class BotNotFoundError(Exception):
    """Bot ne postoji ni u jednoj aktivnoj father semi."""


class RegistryUnavailableError(Exception):
    """Registry je nekonzistentan: nijedna aktivna father sema nije citljiva."""


@dataclass(frozen=True)
class FatherRef:
    father_id: str
    schema: str
    port: int | None


def _resolve_schema(schema_name: str | None, father_id: str = "?") -> str | None:
    """Vrati bezbedno ime seme za SQL: registry vrednost ili FATHER_SCHEMA fallback.

    `father_registry.schema_name` zna da bude NULL (npr. posle recreate-a reda),
    pa fallback na FATHER_SCHEMA cuva API od lazno praznih rezultata. Imena koja
    nisu bezbedan SQL identifikator se odbijaju (sprecava injection kroz podatke).
    """
    raw = (schema_name or "").strip() or FATHER_SCHEMA
    if not _IDENT_RE.match(raw):
        logger.error(
            "Nevazece ime seme u father_registry: %r (father_id=%s)", raw, father_id
        )
        return None
    return raw


async def _active_fathers(session) -> list[FatherRef]:
    result = await session.execute(
        text(
            "SELECT father_id, schema_name, port "
            "FROM godfather.father_registry WHERE is_active = true"
        )
    )
    refs: list[FatherRef] = []
    for row in result:
        schema = _resolve_schema(row.schema_name, row.father_id)
        if schema is None:
            continue
        refs.append(FatherRef(row.father_id, schema, row.port))
    return refs


async def _find_bot_father(session, bot_id: str) -> FatherRef:
    """Nadji fathera koji drzi bota; jasno razlikuj 'nema bota' od 'registry pukao'."""
    fathers = await _active_fathers(session)
    failures = 0
    for father in fathers:
        try:
            found = await session.execute(
                text(f'SELECT 1 FROM "{father.schema}".bot_registry WHERE bot_id = :bid'),
                {"bid": bot_id},
            )
            if found.first():
                return father
        except SQLAlchemyError as exc:
            failures += 1
            logger.warning(
                "Ne mogu da citam %s.bot_registry (father_id=%s): %s",
                father.schema,
                father.father_id,
                exc,
            )

    if fathers and failures == len(fathers):
        raise RegistryUnavailableError(
            f"nijedna aktivna father sema nije citljiva ({len(fathers)} kandidata)"
        )
    raise BotNotFoundError(bot_id)
