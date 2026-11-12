"""Father spawning and health wait."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

import aiohttp

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.godfather.orchestrator.errors import OrchestratorError
from src.godfather.orchestrator.helpers import _gf_cfg
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

SPAWN_HEALTH_WAIT_S = 15
TERMINATE_TIMEOUT_S = 5.0


async def _terminate_and_collect_stderr(proc, timeout_s: float = TERMINATE_TIMEOUT_S) -> str:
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
            await asyncio.wait_for(proc.wait(), timeout=timeout_s)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=timeout_s)
            except asyncio.TimeoutError:
                pass
    try:
        _stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except Exception:
        return ""
    return (stderr or b"").decode(errors="replace")


async def _wait_healthy(url: str, deadline_s: float = SPAWN_HEALTH_WAIT_S) -> bool:
    deadline = asyncio.get_event_loop().time() + deadline_s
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


async def spawn_father(
    db_cfg: DatabaseConfig,
    father_id: str | None = None,
    schema_name: str | None = None,
    port: int | None = None,
    procs: dict | None = None,  # prima se radi kompatibilnosti; shutdown je HTTP-based
) -> dict:
    """Pokreće novu father instancu i vraća dict sa njenim podacima.

    Vraća `{"father_id", "api_url", "db_schema", "port"}` — ugovor koji čita
    `lifecycle.takeover()`. Ako `father_id`/`schema_name` nisu dati, generiše ih.
    Ne bira postojeće fathere — pozivač prvo treba da pozove `pick_father()`.
    """
    if father_id is None:
        import uuid
        father_id = f"father_{uuid.uuid4().hex[:8]}"
    if schema_name is None:
        import uuid
        schema_name = f"father_{uuid.uuid4().hex[:8]}"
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
        raise OrchestratorError(
            f"Father {father_id} failed to become healthy on port {port}. "
            f"stderr: {stderr_text[:200] or 'empty'}"
        )

    # Register in DB
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        row = FatherRegistry(
            father_id=father_id,
            schema_name=schema_name,
            port=port,
            is_active=True,
            status="active",
            managed_by="orchestrator",
        )
        session.add(row)
        await session.commit()

    if procs is not None:
        procs[father_id] = proc

    logger.info("Spawned father %s on port %d", father_id, port)
    return {
        "father_id": father_id,
        "api_url": api_url,
        "db_schema": schema_name,
        "port": port,
    }
