"""Health checks and monitoring."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import aiohttp
from sqlalchemy import select, true

import src.database as database
from src.config import DatabaseConfig
from src.godfather.orchestrator.helpers import _api_url
from src.godfather.orchestrator.lifecycle import _attempt_restart, takeover
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

HEALTH_INTERVAL_S = 30
HEALTH_TIMEOUT_S = 5
HEALTH_MAX_FAILS = 3
SPAWN_HEALTH_WAIT_S = 15
RESTART_MAX_PER_WINDOW = 3
RESTART_WINDOW_SECONDS = 600  # 10 minutes


class OrchestratorError(RuntimeError):
    """Greška orkestracije father instanci."""


async def _ping(url: str) -> bool:
    try:
        async with aiohttp.ClientSession() as http_session:
            async with session.get(f"{url}/health", timeout=aiohttp.ClientTimeout(total=HEALTH_TIMEOUT_S)) as resp:
                return resp.status == 200
    except Exception:
        return False


async def check_all_fathers(
    db_cfg: DatabaseConfig,
    config_dir: Path = Path("config"),
    procs: dict[str, asyncio.subprocess.Process] | None = None,
) -> list[str]:
    """Jedna health iteracija. Vraća ID-eve koji su OVOM proverom pali u dead."""
    sm = database.get_sessionmaker(db_cfg)

    # Import spawn_father here to allow monkeypatching in tests
    from src.godfather.orchestrator import spawn_father as spawn_father_func

    # Health check: ping active/starting fathers AND dead managed fathers (to detect recovery)
    async with sm() as db_session:
        rows = (
            await db_session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.status.in_(("active", "starting", "dead")),
                    # Only include dead if managed by orchestrator
                    (FatherRegistry.status != "dead") | (FatherRegistry.managed_by == "orchestrator"),
                )
            )
        ).scalars().all()
        targets = [(r.father_id, _api_url(r)) for r in rows]

    results: dict[str, bool] = {}
    for fid, url in targets:
        try:
            results[fid] = await _ping(url)
        except Exception:
            results[fid] = False

    flipped: list[str] = []
    async with sm() as db_session:
        for fid, ok in results.items():
            row = (
                await db_session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == fid)
                )
            ).scalar_one()
            if ok:
                row.fail_count = 0
                # If dead managed father recovers, mark as active
                if row.status == "dead" and row.managed_by == "orchestrator":
                    row.status = "active"
                continue
            row.fail_count = (row.fail_count or 0) + 1
            if row.fail_count >= HEALTH_MAX_FAILS and row.status != "dead":
                row.status = "dead"
                flipped.append(fid)
        await db_session.commit()

    # Attempt restart for managed fathers that flipped to dead THIS check
    for fid in flipped:
        async with sm() as db_session:
            row = (
                await db_session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == fid)
                )
            ).scalar_one()
            if row.managed_by == "orchestrator":
                restarted = await _attempt_restart(db_cfg, row, spawn_father_func, procs=procs)
                # Always commit restart_count increment (policy counts attempts, not just successes)
                await db_session.commit()
                if restarted:
                    logger.info("Restarted managed father %s (restart #%d)", fid, row.restart_count)
                else:
                    logger.warning("Restart blocked for managed father %s (limit reached)", fid)

    # Also attempt restart for OTHER dead managed fathers (persistent restart attempts)
    async with sm() as db_session:
        dead_managed = (
            await db_session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.managed_by == "orchestrator",
                    FatherRegistry.status == "dead",
                    ~FatherRegistry.father_id.in_(flipped) if flipped else true(),
                )
            )
        ).scalars().all()

    for row in dead_managed:
        async with sm() as db_session:
            # Re-fetch in new session to avoid detached instance issues
            row = (
                await db_session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == row.father_id)
                )
            ).scalar_one()
            restarted = await _attempt_restart(db_cfg, row, spawn_father_func, procs=procs)
            await db_session.commit()
            if restarted:
                logger.info("Restarted dead managed father %s (restart #%d)", row.father_id, row.restart_count)
            else:
                logger.warning("Restart blocked for dead managed father %s (limit reached)", row.father_id)

    for fid in flipped:
        try:
            await takeover(db_cfg, fid, config_dir=config_dir)
        except OrchestratorError:
            logger.exception("Takeover za %s nije uspeo", fid)
    return flipped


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
    async with sm() as db_session:
        rows = (
            await db_session.execute(
                select(FatherRegistry).where(FatherRegistry.is_active.is_(True))
            )
        ).scalars().all()
        for row in rows:
            url = _api_url(row)
            try:
                async with aiohttp.ClientSession() as http_session:
                    await http_session.post(f"{url}/shutdown", timeout=aiohttp.ClientTimeout(total=5))
            except Exception:
                logger.exception("Failed to shutdown father %s", row.father_id)
            # Mark father as stopped in database
            row.status = "stopped"
            row.is_active = False
        await db_session.commit()
