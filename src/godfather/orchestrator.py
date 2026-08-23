"""F6-8: Orkestracija father instanci (izbor, spawn, health, takeover)."""
from __future__ import annotations

import asyncio
import logging
import socket
import sys

import aiohttp
from sqlalchemy import func, select, text

import src.config as config_mod
from src.config import DEFAULT_FATHER_API_URL, DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

HEALTH_INTERVAL_S = 30
HEALTH_TIMEOUT_S = 5
HEALTH_MAX_FAILS = 3
SPAWN_HEALTH_WAIT_S = 15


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


def _free_port(start: int = 8001) -> int:
    port = start
    while True:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                port += 1


async def _wait_healthy(url: str, deadline_s: float = SPAWN_HEALTH_WAIT_S) -> bool:
    loop = asyncio.get_running_loop()
    end = loop.time() + deadline_s
    async with aiohttp.ClientSession() as http:
        while loop.time() < end:
            try:
                async with http.get(
                    f"{url}/health", timeout=aiohttp.ClientTimeout(total=2)
                ) as resp:
                    if resp.status == 200:
                        return True
            except Exception:
                pass
            await asyncio.sleep(0.5)
    return False


async def spawn_father(
    db_cfg: DatabaseConfig,
    procs: dict[str, asyncio.subprocess.Process] | None = None,
) -> dict:
    """Kreira novu father instancu: registar red + subprocess + health wait."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        n = (
            await session.execute(select(func.count()).select_from(FatherRegistry))
        ).scalar_one()
        father_id = f"father{n + 1}"
        while (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == father_id)
            )
        ).scalar_one_or_none() is not None:
            n += 1
            father_id = f"father{n + 1}"
        port = _free_port()
        schema = _safe_schema(father_id)
        row = FatherRegistry(
            father_id=father_id,
            api_key_hash="",
            status="starting",
            managed_by="orchestrator",
            port=port,
            schema_name=schema,
        )
        session.add(row)
        await session.commit()

    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "src.bot.father",
        "--father-id", father_id, "--port", str(port), "--schema", schema,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    if procs is not None:
        procs[father_id] = proc

    url = f"http://127.0.0.1:{port}"
    if await _wait_healthy(url):
        async with sm() as session:
            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == father_id)
                )
            ).scalar_one()
            row.status = "active"
            await session.commit()
        logger.info("Spawnovan father %s na portu %s", father_id, port)
        return {"father_id": father_id, "api_url": url, "db_schema": schema}

    if proc.returncode is None:
        proc.terminate()
    async with sm() as session:
        stale = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == father_id)
            )
        ).scalar_one_or_none()
        if stale is not None:
            await session.delete(stale)
            await session.commit()
    raise OrchestratorError(f"father {father_id} nije startovao na portu {port}")


async def stop_managed_fathers(app) -> None:
    """aiohttp cleanup: SIGTERM spawnovanim fatherima ovog procesa."""
    procs: dict = app.get("_father_procs") or {}
    for fid, proc in list(procs.items()):
        if proc.returncode is None:
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            proc.kill()
        procs.pop(fid, None)
    sm = get_sessionmaker(app["db_cfg"])
    async with sm() as session:
        rows = (
            await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.managed_by == "orchestrator",
                    FatherRegistry.status.notin_(("stopped", "dead")),
                )
            )
        ).scalars().all()
        for r in rows:
            r.status = "stopped"
        await session.commit()
