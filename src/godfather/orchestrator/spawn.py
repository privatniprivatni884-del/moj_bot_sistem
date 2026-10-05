"""Father spawning and health wait."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
import uuid
from pathlib import Path

import aiohttp

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.godfather.orchestrator.helpers import _gf_cfg
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

SPAWN_HEALTH_WAIT_S = 15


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
    procs: dict | None = None,  # Accept but ignore - for backward compat
) -> tuple[str, int]:
    """Pokreće novu father instancu. Vraća (api_url, port).

    If father_id/schema_name not provided, picks an active father from registry
    or creates a new one with auto-generated ID.
    """
    if father_id is None or schema_name is None:
        # Pick or create father from registry
        from src.godfather.orchestrator.selection import pick_father
        picked = await pick_father(db_cfg)
        if picked:
            father_id, _, schema_name = picked
        else:
            # Generate new father_id
            import uuid
            father_id = father_id or f"father_{uuid.uuid4().hex[:8]}"
            schema_name = schema_name or f"father_{uuid.uuid4().hex[:8]}"
    if port is None:
        from src.godfather.orchestrator.selection import _free_port
        port = _free_port()

    cfg = _gf_cfg()
    python_exe = sys.executable
    father_entry = getattr(getattr(cfg, "paths", None), "father_entry", None) or "src/bot/father.py"
    script = Path(father_entry).resolve()

    env = {
        **dict(subprocess.os.environ),
        "FATHER_ID": father_id,
        "FATHER_SCHEMA": schema_name,
        "FATHER_PORT": str(port),
        "FATHER_DB_DSN": cfg.database.url,
    }

    proc = await asyncio.create_subprocess_exec(
        python_exe, str(script),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    # Wait for health
    api_url = f"http://127.0.0.1:{port}"
    healthy = await _wait_healthy(api_url)
    if not healthy:
        proc.terminate()
        await proc.wait()
        raise RuntimeError(f"Father {father_id} failed to become healthy on port {port}")

    # Register in DB
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        row = FatherRegistry(
            father_id=father_id,
            schema_name=schema_name,
            port=port,
            is_active=True,
            status="active",
        )
        session.add(row)
        await session.commit()

    logger.info("Spawned father %s on port %d", father_id, port)
    return api_url, port
