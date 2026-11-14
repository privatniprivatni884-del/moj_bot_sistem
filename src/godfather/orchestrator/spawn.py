"""Father spawning and health wait."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import uuid
from pathlib import Path

import aiohttp
from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.exc import IntegrityError

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.godfather.orchestrator.errors import OrchestratorError
from src.godfather.orchestrator.helpers import _gf_cfg
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

SPAWN_HEALTH_WAIT_S = 15
TERMINATE_TIMEOUT_S = 5.0


async def _terminate_and_collect_stderr(proc, timeout_s: float = 5.0) -> str:
    """Prekini proces pa tek onda pročitaj izlaz.

    Redosled je bitan: `await proc.communicate()` na procesu koji je živ ali
    nezdrav visi dok se proces sam ne završi. Zato prvo `terminate()` (+ `kill`
    posle timeout-a), pa `communicate()`. Vraća stderr (ili prazan string).
    """
    if proc.returncode is None:
        try:
            proc.terminate()
        except ProcessLookupError:
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=5.0)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                pass
    try:
        _stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=5.0)
    except Exception:
        return ""
    return (stderr or b"").decode(errors="replace")


async def _wait_healthy(url: str, deadline_s: float = 15) -> bool:
    deadline = asyncio.get_event_loop().time() + 15
    async with aiohttp.ClientSession() as session:
        while asyncio.get_event_loop().time() < deadline:
            try:
                async with session.get(f"{url}/health", timeout=aiohttp.ClientTimeout(total=2)) as resp:
                    if resp.status == 200:
                        return True
            except Exception:
                pass
            await asyncio.sleep(1)
    return False


async def _reserve_father_id(db_cfg: DatabaseConfig, prefix: str = "father") -> tuple[str, str]:
    """Generate and reserve unique father_id and schema_name using atomic checks.

    Checks uniqueness of both IDs atomically before inserting.
    Returns (father_id, schema_name).
    """
    max_attempts = 10

    sm = get_sessionmaker(db_cfg)
    for _ in range(max_attempts):
        father_id = f"father_{uuid.uuid4().hex[:12]}"
        schema_name = f"father_{uuid.uuid4().hex[:12]}"

        try:
            async with sm() as session:
                # Provera i rezervacija su u ISTOJ transakciji: red se commit-uje
                # samo ako je provera prošla. UNIQUE(father_id) je backstop za race.
                async with session.begin():
                    conflict = await session.execute(
                        select(FatherRegistry.father_id).where(
                            or_(
                                FatherRegistry.father_id == father_id,
                                FatherRegistry.schema_name == schema_name,
                            )
                        )
                    )
                    if conflict.first():
                        continue  # Try another pair

                    session.add(
                        FatherRegistry(
                            father_id=father_id,
                            schema_name=schema_name,
                            name="",
                            port=0,
                            is_active=False,
                            status="starting",
                            managed_by="orchestrator",
                        )
                    )
            return father_id, schema_name
        except IntegrityError:
            # Race: neko je u međuvremenu zauzeo ID — probaj drugi par.
            logger.warning("Reservation conflict for %s/%s, retrying", father_id, schema_name)
            continue

    raise OrchestratorError(
        f"Failed to reserve unique father ID after {max_attempts} attempts"
    )


async def spawn_father(
    db_cfg: DatabaseConfig,
    father_id: str | None = None,
    schema_name: str | None = None,
    port: int | None = None,
) -> dict:
    """Pokreće novu father instancu i vraća dict sa njenim podacima.

    Vraća `{"father_id", "api_url", "db_schema", "port"}` — ugovor koji čita
    `lifecycle.takeover()`. Ako `father_id`/`schema_name` nisu dati, generiše ih.
    Ne bira postojeće fathere — pozivač prvo treba da pozove `pick_father()`.
    """
    logger.info(f"spawn_father called with father_id={father_id}, schema_name={schema_name}, port={port}")

    # If father_id and schema_name are provided, use them (for takeover)
    if father_id is not None and schema_name is not None:
        # Dozvoli restart istog father-a (red u registry-ju je njegov), ali odbij
        # slučaj da NEKI DRUGI father već drži isti father_id ili schema_name.
        sm = get_sessionmaker(db_cfg)
        async with sm.begin() as session:
            conflict = await session.execute(
                select(FatherRegistry.father_id).where(
                    or_(
                        FatherRegistry.father_id == father_id,
                        FatherRegistry.schema_name == schema_name,
                    ),
                    ~and_(
                        FatherRegistry.father_id == father_id,
                        FatherRegistry.schema_name == schema_name,
                    ),
                )
            )
            if conflict.first():
                raise OrchestratorError(
                    f"father_id={father_id} or schema_name={schema_name} already exists"
                )

        if port is None:
            from src.godfather.orchestrator.selection import _free_port
            port = _free_port()
    else:
        # Generate and reserve unique IDs
        father_id, schema_name = await _reserve_father_id(db_cfg)
        if port is None:
            from src.godfather.orchestrator.selection import _free_port
            port = _free_port()

    cfg = _gf_cfg()
    python_exe = sys.executable
    father_entry = getattr(getattr(cfg, "paths", None), "father_entry", None) or "src/bot/father.py"
    script = Path(father_entry).resolve()
    project_root = Path(__file__).resolve().parents[3]  # src/godfather/orchestrator/spawn.py -> project root

    env = {
        **dict(os.environ),
        "FATHER_ID": father_id,
        "FATHER_SCHEMA": schema_name,
        "FATHER_PORT": str(port),
        "FATHER_DB_DSN": cfg.database.url,
        "PYTHONPATH": str(project_root) + ":" + os.environ.get("PYTHONPATH", ""),
    }

    proc = await asyncio.create_subprocess_exec(
        python_exe, str(script),
        "--father-id", father_id,
        "--port", str(port),
        "--schema", schema_name,
        env=env,
        cwd=str(project_root),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    # Wait for health
    api_url = f"http://127.0.0.1:{port}"
    healthy = await _wait_healthy(api_url)
    if not healthy:
        # Prvo ugasi proces, pa tek onda čitaj izlaz — inače communicate() visi.
        stderr_text = await _terminate_and_collect_stderr(proc)
        logger.error(
            "Father %s failed to start on port %d. stderr: %s",
            father_id,
            port,
            stderr_text[:500] or "empty",
        )
        # Clean up the reserved entry
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            async with session.begin():
                await session.execute(
                    delete(FatherRegistry).where(FatherRegistry.father_id == father_id)
                )
        raise OrchestratorError(
            f"Father {father_id} failed to become healthy on port {port}. "
            f"stderr: {stderr_text[:200] or 'empty'}"
        )

    # Update the reserved entry with actual values
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        async with session.begin():
            await session.execute(
                update(FatherRegistry)
                .where(FatherRegistry.father_id == father_id)
                .values(
                    port=port,
                    is_active=True,
                    status="active",
                    managed_by="orchestrator",
                )
            )

    logger.info("Spawned father %s on port %d", father_id, port)
    return {
        "father_id": father_id,
        "api_url": f"http://127.0.0.1:{port}",
        "db_schema": schema_name,
        "port": port,
    }
