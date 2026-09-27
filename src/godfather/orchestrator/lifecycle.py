"""Father lifecycle operations: restart, takeover, child updates."""

from __future__ import annotations

import logging

import aiohttp
from sqlalchemy import select, text

import src.database as database
from src.config import DatabaseConfig
from src.godfather.orchestrator.helpers import _api_url, _safe_schema
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

RESTART_MAX_PER_WINDOW = 3
RESTART_WINDOW_SECONDS = 600


async def _attempt_restart(
    db_cfg: DatabaseConfig,
    father_id: str,
    schema_name: str,
    port: int,
) -> bool:
    """Pokušaj restart father instance."""
    url = _api_url(FatherRegistry(father_id=father_id, schema_name=schema_name, port=port))
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(f"{url}/restart", timeout=aiohttp.ClientTimeout(total=10)) as resp:
                return resp.status == 200
    except Exception:
        logger.exception("Restart failed for %s", father_id)
        return False


async def takeover(
    db_cfg: DatabaseConfig,
    from_father_id: str,
    to_father_id: str,
) -> bool:
    """Preuzmi botove sa jednog father na drugi."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        from_row = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == from_father_id)
            )
        ).scalar_one_or_none()
        to_row = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == to_father_id)
            )
        ).scalar_one_or_none()

        if not from_row or not to_row:
            return False

        from_schema = _safe_schema(from_row.schema_name)
        _ = _safe_schema(to_row.schema_name)

        # Prebaci botove
        await session.execute(
            text(f'UPDATE "{from_schema}".bot_registry SET father_id = :to_id WHERE father_id = :from_id'),
            {"to_id": to_father_id, "from_id": from_father_id},
        )
        await session.commit()

    logger.info("Takeover: %s -> %s", from_father_id, to_father_id)
    return True


def update_child_father_url(father_id: str, schema: str, port: int) -> str:
    """Ažurira child konfiguraciju za novog father-a."""
    return f"http://127.0.0.1:{port}"
