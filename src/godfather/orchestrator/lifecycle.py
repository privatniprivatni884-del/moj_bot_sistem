"""Father lifecycle operations: restart, takeover, child updates."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import toml
from sqlalchemy import select, text

import src.database as database
from src.config import DatabaseConfig
from src.godfather.orchestrator.helpers import _api_url, _safe_schema
from src.godfather.orchestrator.selection import pick_father
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

RESTART_MAX_PER_WINDOW = 3
RESTART_WINDOW_SECONDS = 600


def _resolve_config_dir(db_cfg: DatabaseConfig, config_dir: Path) -> Path:
    """Resolve config directory, falling back to database directory if default doesn't exist."""
    if config_dir.exists():
        return config_dir
    # Try to find config dir relative to database file
    # db_cfg.url format: sqlite+aiosqlite:///path/to/db
    match = re.match(r'sqlite\+aiosqlite:///(.+)', db_cfg.url)
    if match:
        db_path = Path(match.group(1))
        potential = db_path.parent / "conf"
        if potential.exists():
            return potential
    return config_dir


async def _attempt_restart(
    db_cfg: DatabaseConfig,
    father: FatherRegistry,
    spawn_father_func,
    procs: dict[str, asyncio.subprocess.Process] | None = None,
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
        await spawn_father_func(db_cfg, procs=procs)
        return True
    except Exception:
        return False


async def takeover(
    db_cfg: DatabaseConfig,
    dead_father_id: str,
    to_father_id: str | None = None,
    config_dir: Path = Path("conf"),
) -> dict:
    """Preuzmi botove sa mrtvog fathera na ciljni - kopiraj botove u target schema i ažuriraj child TOML-ove.

    Ako to_father_id nije prosleđen, pronađi dostupnog fathera ili spawni novog (baseline ponašanje).
    """
    # Resolve config directory (fallback to database directory)
    config_dir = _resolve_config_dir(db_cfg, config_dir)

    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        dead_row = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == dead_father_id)
            )
        ).scalar_one_or_none()

        if not dead_row:
            return {"moved": 0, "target": ""}

        old_schema = _safe_schema(dead_row.schema_name or "father")

        # Find or spawn target father
        if to_father_id:
            target_row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == to_father_id)
                )
            ).scalar_one_or_none()
            if not target_row:
                return {"moved": 0, "target": to_father_id}
            tgt_id = target_row.father_id
            tgt_url = _api_url(target_row)
            tgt_schema = _safe_schema(target_row.schema_name or "father")
        else:
            target = await pick_father(db_cfg)
            # Validate target: must not be the dead father, must be active
            if target is not None:
                tgt_id, tgt_url, tgt_schema = target
                target_row = (
                    await session.execute(
                        select(FatherRegistry).where(FatherRegistry.father_id == tgt_id)
                    )
                ).scalar_one_or_none()
                if target_row is None or target_row.father_id == dead_father_id or target_row.status == "dead":
                    target = None
            if target is None:
                # Spawn new father (use spawn_father which returns father info like baseline)
                from src.godfather.orchestrator import spawn_father as spawn_father_func
                spawned = await spawn_father_func(db_cfg)
                tgt_id = spawned["father_id"]
                tgt_url = spawned["api_url"]
                tgt_schema = spawned["db_schema"]
                target_row = (
                    await session.execute(
                        select(FatherRegistry).where(FatherRegistry.father_id == tgt_id)
                    )
                ).scalar_one()
            else:
                tgt_id, tgt_url, tgt_schema = target
                target_row = (
                    await session.execute(
                        select(FatherRegistry).where(FatherRegistry.father_id == tgt_id)
                    )
                ).scalar_one()

        # Get bots to move
        bots_result = await session.execute(
            text(f'SELECT bot_id, token_encrypted, owner_telegram_id, template, status FROM "{old_schema}".bot_registry')
        )
        bots = bots_result.fetchall()
        inserted = 0
        bot_ids = []

        # Attach target schema if needed
        result = await session.execute(text("PRAGMA database_list"))
        dbs = [row[1] for row in result.fetchall()]
        if tgt_schema not in dbs:
            db_url = db_cfg.url.replace('sqlite+aiosqlite:///', '')
            target_db_path = db_url.replace('integration.db', f'{tgt_schema}.db')
            await session.execute(text(f"ATTACH DATABASE '{target_db_path}' AS {tgt_schema}"))

        for bot_id, tok, owner, tmpl, status in bots:
            bot_ids.append(bot_id)
            exists = (
                await session.execute(
                    text(f'SELECT 1 FROM "{tgt_schema}".bot_registry WHERE bot_id = :b'),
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

        if inserted > 0:
            dead_row.child_bot_count = 0
            target_row.child_bot_count = (target_row.child_bot_count or 0) + inserted
            await session.commit()

    # Update child TOML files with new father api_url
    moved = 0
    for bot_id in bot_ids:
        if update_child_father_url(bot_id, tgt_url, config_dir):
            moved += 1

    logger.warning("TAKEOVER: %s → %s (%s/%s botova)", dead_father_id, tgt_id, moved, len(bot_ids))
    return {"moved": moved, "target": tgt_id}


def update_child_father_url(
    bot_id: str, api_url: str, config_dir: Path = Path("conf")
) -> bool:
    """Ažurira child TOML konfiguraciju sa novim father api_url."""
    path = Path(config_dir) / f"{bot_id}.toml"
    if not path.exists():
        return False
    data = toml.load(path)
    data.setdefault("father", {})["api_url"] = api_url
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(data, f)
    return True
