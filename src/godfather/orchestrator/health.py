"""Health checks and monitoring."""

from __future__ import annotations

import asyncio
import logging

import aiohttp
from sqlalchemy import select

import src.database as database
from src.config import DatabaseConfig
from src.godfather.orchestrator.helpers import _api_url
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

HEALTH_INTERVAL_S = 30
HEALTH_TIMEOUT_S = 5
HEALTH_MAX_FAILS = 3


async def _ping(url: str) -> bool:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{url}/health", timeout=aiohttp.ClientTimeout(total=HEALTH_TIMEOUT_S)) as resp:
                return resp.status == 200
    except Exception:
        return False


async def check_all_fathers(db_cfg: DatabaseConfig) -> dict:
    """Proveri health svih aktivnih father instanci."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.is_active.is_(True),
                    FatherRegistry.status.in_(("active", "starting")),
                )
            )
        ).scalars().all()

    results = {}
    for row in rows:
        url = _api_url(row)
        healthy = await _ping(url)
        results[row.father_id] = {"url": url, "healthy": healthy, "schema": row.schema_name}
    return results


async def health_loop(app) -> None:
    """Periodična provera health father instanci."""
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        logger.warning("health_loop: db_cfg not in app")
        return

    while True:
        try:
            await check_all_fathers(db_cfg)
        except Exception:
            logger.exception("health_loop error")
        await asyncio.sleep(HEALTH_INTERVAL_S)


async def stop_managed_fathers(app) -> None:
    """Zaustavi sve manageovane father instance pri shutdown-u."""
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return

    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.is_active.is_(True))
            )
        ).scalars().all()
        for row in rows:
            url = _api_url(row)
            try:
                async with aiohttp.ClientSession() as session:
                    await session.post(f"{url}/shutdown", timeout=aiohttp.ClientTimeout(total=5))
            except Exception:
                logger.exception("Failed to shutdown father %s", row.father_id)
