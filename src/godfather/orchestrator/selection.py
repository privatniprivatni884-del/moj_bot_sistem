"""Father instance selection logic."""

from __future__ import annotations

import socket

from sqlalchemy import select, text

import src.database as database
from src.config import DatabaseConfig
from src.godfather.orchestrator.helpers import _api_url, _gf_cfg, _safe_schema
from src.models.father import FATHER_SCHEMA
from src.models.godfather import FatherRegistry


async def pick_father(db_cfg: DatabaseConfig) -> tuple[str, str, str] | None:
    """Aktivni father sa najmanje botova ispod limita → (id, api_url, schema)."""
    max_bots = _gf_cfg().godfather.max_bots_per_father
    sm = database.get_sessionmaker(db_cfg)
    best: tuple[str, str, str] | None = None
    best_count = -1
    async with sm() as session:
        rows = (
            await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.is_active.is_(True),
                    FatherRegistry.status.in_(("active", "starting")),
                )
            )
        ).scalars().all()
        for row in rows:
            schema = _safe_schema(row.schema_name or FATHER_SCHEMA)
            count = (
                await session.execute(
                    text(f'SELECT COUNT(*) FROM "{schema}".bot_registry')
                )
            ).scalar_one()
            if count >= max_bots:
                continue
            if best is None or count < best_count:
                best = (row.father_id, _api_url(row), schema)
                best_count = count
    return best


def _free_port(start: int = 8001) -> int:
    port = start
    while True:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return port
        except OSError:
            port += 1
