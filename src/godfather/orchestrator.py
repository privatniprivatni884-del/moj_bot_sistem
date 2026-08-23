"""F6-8: Orkestracija father instanci (izbor, spawn, health, takeover)."""
from __future__ import annotations

import logging

from sqlalchemy import select, text

import src.config as config_mod
from src.config import DEFAULT_FATHER_API_URL, DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)


class OrchestratorError(RuntimeError):
    """Greška orkestracije father instanci."""


def _safe_schema(name: str) -> str:
    if not name or not all(c.isalnum() and c.isascii() for c in name) or name[0].isdigit():
        raise OrchestratorError(f"neispravno ime šeme: {name!r}")
    return name


def _gf_cfg() -> config_mod.Config:
    return config_mod.load_config("config")


def _api_url(row: FatherRegistry) -> str:
    return f"http://127.0.0.1:{row.port}" if row.port else DEFAULT_FATHER_API_URL


async def pick_father(db_cfg: DatabaseConfig) -> tuple[str, str, str] | None:
    """Aktivni father sa najmanje botova ispod limita → (id, api_url, schema)."""
    max_bots = _gf_cfg().godfather.max_bots_per_father
    sm = get_sessionmaker(db_cfg)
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
