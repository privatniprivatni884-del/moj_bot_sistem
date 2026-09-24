"""F6-8: Orkestracija father instanci (izbor, spawn, health, takeover)."""
from __future__ import annotations

import asyncio
import logging
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import toml
from sqlalchemy import func, select, text, true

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
RESTART_MAX_PER_WINDOW = 3
RESTART_WINDOW_SECONDS = 600  # 10 minutes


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


async def _ping(url: str) -> bool:
    try:
        async with aiohttp.ClientSession() as http:
            async with http.get(
                f"{url}/health", timeout=aiohttp.ClientTimeout(total=HEALTH_TIMEOUT_S)
            ) as resp:
                return resp.status == 200
    except Exception:
        return False


async def _attempt_restart(
    db_cfg: DatabaseConfig, father: FatherRegistry, procs: dict[str, asyncio.subprocess.Process] | None = None
) -> bool:
    """Attempt to restart a managed father. Returns True if restarted."""
    now = datetime.now(timezone.utc)

    # Check restart policy: max 3 restarts per 10 minutes
    if father.restart_count >= RESTART_MAX_PER_WINDOW:
        if father.restart_window_start:
            # Ensure both datetimes are timezone-aware for comparison
            window_start = father.restart_window_start
            if window_start.tzinfo is None:
                window_start = window_start.replace(tzinfo=timezone.utc)
            if (now - window_start).total_seconds() < RESTART_WINDOW_SECONDS:
                logger.warning("Father %s exceeded restart limit (3/10min)", father.father_id)
                return False
        # Window expired or no window_start - reset window
        father.restart_count = 0
        father.restart_window_start = now

    # Increment restart count on ATTEMPT (not just success) - policy counts attempts
    father.restart_count += 1
    if father.restart_count == 1:
        father.restart_window_start = now
    father.last_restart_at = now

    try:
        await spawn_father(db_cfg, procs=procs)
        return True
    except OrchestratorError:
        return False


async def check_all_fathers(
    db_cfg: DatabaseConfig,
    config_dir: Path = Path("config"),
    procs: dict[str, asyncio.subprocess.Process] | None = None,
) -> list[str]:
    """Jedna health iteracija. Vraća ID-eve koji su OVOM proverom pali u dead."""
    sm = get_sessionmaker(db_cfg)

    # Health check: ping active/starting fathers AND dead managed fathers (to detect recovery)
    async with sm() as session:
        rows = (
            await session.execute(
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
    async with sm() as session:
        for fid, ok in results.items():
            row = (
                await session.execute(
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
        await session.commit()

    # Attempt restart for managed fathers that flipped to dead THIS check
    for fid in flipped:
        async with sm() as session:
            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == fid)
                )
            ).scalar_one()
            if row.managed_by == "orchestrator":
                restarted = await _attempt_restart(db_cfg, row, procs=procs)
                # Always commit restart_count increment (policy counts attempts, not just successes)
                await session.commit()
                if restarted:
                    logger.info("Restarted managed father %s (restart #%d)", fid, row.restart_count)
                else:
                    logger.warning("Restart blocked for managed father %s (limit reached)", fid)

    # Also attempt restart for OTHER dead managed fathers (persistent restart attempts)
    async with sm() as session:
        dead_managed = (
            await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.managed_by == "orchestrator",
                    FatherRegistry.status == "dead",
                    ~FatherRegistry.father_id.in_(flipped) if flipped else true(),
                )
            )
        ).scalars().all()

    for row in dead_managed:
        async with sm() as session:
            # Re-fetch in new session to avoid detached instance issues
            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == row.father_id)
                )
            ).scalar_one()
            restarted = await _attempt_restart(db_cfg, row, procs=procs)
            await session.commit()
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


def update_child_father_url(
    bot_id: str, api_url: str, config_dir: Path = Path("config")
) -> bool:
    path = Path(config_dir) / f"{bot_id}.toml"
    if not path.exists():
        return False
    data = toml.load(path)
    data.setdefault("father", {})["api_url"] = api_url
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(data, f)
    return True


async def takeover(
    db_cfg: DatabaseConfig,
    dead_father_id: str,
    config_dir: Path = Path("config"),
) -> dict:
    """Kopira botove mrtvog fathera ciljnom fatheru i ažurira child TOML-ove."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        dead = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == dead_father_id)
            )
        ).scalar_one()
        old_schema = _safe_schema(dead.schema_name or FATHER_SCHEMA)

        target = await pick_father(db_cfg)
        if target is None:
            spawned = await spawn_father(db_cfg)
            target = (spawned["father_id"], spawned["api_url"], spawned["db_schema"])
        tgt_id, tgt_url, tgt_schema = target

        bots = (
            await session.execute(
                text(
                    'SELECT bot_id, token_encrypted, owner_telegram_id, template, status '
                    f'FROM "{old_schema}".bot_registry'
                )
            )
        ).all()
        inserted = 0
        for bot_id, tok, owner, tmpl, status in bots:
            exists = (
                await session.execute(
                    text(
                        f'SELECT 1 FROM "{tgt_schema}".bot_registry '
                        "WHERE bot_id = :b"
                    ),
                    {"b": bot_id},
                )
            ).scalar_one_or_none()
            if exists:
                continue
            await session.execute(
                text(
                    f'INSERT INTO "{tgt_schema}".bot_registry '
                    "(bot_id, token_encrypted, owner_telegram_id, template, "
                    "status, is_active, cross_learning_enabled, privacy_kb_propagation, "
                    "privacy_schedule_mining, privacy_missing_service, cross_template_enabled) "
                    "VALUES (:b, :t, :o, :tp, :st, 1, 1, 1, 1, 1, 0)"
                ),
                {"b": bot_id, "t": tok, "o": owner, "tp": tmpl, "st": status},
            )
            inserted += 1
        dead.child_bot_count = 0
        tgt_row = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == tgt_id)
            )
        ).scalar_one()
        tgt_row.child_bot_count = (tgt_row.child_bot_count or 0) + inserted
        await session.commit()

    moved = 0
    for bot_id, *_ in bots:
        if update_child_father_url(bot_id, tgt_url, config_dir):
            moved += 1
    logger.warning("TAKEOVER: %s → %s (%s/%s botova)", dead_father_id, tgt_id, moved, len(bots))
    return {"moved": moved, "target": tgt_id}


async def health_loop(app) -> None:
    """Background petlja: ping svakih HEALTH_INTERVAL_S sekundi."""
    db_cfg = app["db_cfg"]
    procs = app.get("_father_procs")
    try:
        while True:
            await asyncio.sleep(HEALTH_INTERVAL_S)
            try:
                await check_all_fathers(db_cfg, procs=procs)
            except Exception:
                logger.exception("health loop iteracija pala")
    except asyncio.CancelledError:
        pass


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
