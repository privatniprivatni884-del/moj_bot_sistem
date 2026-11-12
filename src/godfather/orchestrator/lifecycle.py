"""Father lifecycle operations: restart, takeover, child updates."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

import toml
from prometheus_client import Counter, Histogram
from sqlalchemy import select, text, update

import src.database as database
from src.config import DatabaseConfig
from src.father.observability.circuit_breaker import get_circuit
from src.godfather.orchestrator.helpers import _api_url, _gf_cfg, _safe_schema
from src.godfather.orchestrator.selection import pick_father
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)

# Prometheus metrics
father_restart_attempts = Counter(
    "father_restart_attempts_total",
    "Total restart attempts",
    ["father_id", "result"],
)
father_restart_duration = Histogram(
    "father_restart_duration_seconds",
    "Restart duration in seconds",
    ["father_id"],
)
father_dead_total = Counter(
    "father_dead_total",
    "Total fathers marked dead",
    ["father_id"],
)


def _resolve_config_dir(db_cfg: DatabaseConfig, config_dir: Path) -> Path:
    """Resolve config directory, falling back to database directory if default doesn't exist."""
    if config_dir.exists():
        return config_dir
    # Try to find config dir relative to database file
    # db_cfg.url format: sqlite+aiosqlite:///path/to/db
    match = re.match(r"sqlite\+aiosqlite:///(.+)", db_cfg.url)
    if match:
        db_path = Path(match.group(1))
        potential = db_path.parent / "conf"
        if potential.exists():
            return potential
    return config_dir



async def _simple_restart(
    db_cfg: DatabaseConfig,
    father: "FatherRegistry",
    spawn_father_func,
    procs: dict[str, asyncio.subprocess.Process] | None = None,
) -> bool:
    """Simple restart without exponential backoff (legacy behavior)."""
    cfg = _gf_cfg().father
    now = datetime.now(timezone.utc)

    # Check restart policy: max restarts per window
    if father.restart_count >= cfg.restart_max_per_window:
        if father.restart_window_start:
            window_start = father.restart_window_start
            if window_start.tzinfo is None:
                window_start = window_start.replace(tzinfo=timezone.utc)
            if (now - window_start).total_seconds() < cfg.restart_window_seconds:
                logger.warning(
                    "Father %s exceeded restart limit (%d/%ds)",
                    father.father_id, cfg.restart_max_per_window, cfg.restart_window_seconds
                )
                await _mark_father_dead(db_cfg, father.father_id)
                return False
        # Window expired or no window_start - reset window
        father.restart_count = 0
        father.restart_window_start = now

    # Check max lifetime restarts
    if father.restart_count >= cfg.restart_max_lifetime:
        logger.warning(
            "Father %s exceeded max lifetime restarts (%d)",
            father.father_id, cfg.restart_max_lifetime
        )
        await _mark_father_dead(db_cfg, father.father_id)
        return False

    # No backoff - immediate restart
    father.restart_count += 1
    if father.restart_count == 1:
        father.restart_window_start = now
    father.last_restart_at = now

    try:
        await spawn_father_func(db_cfg, father.father_id, father.schema_name, None, procs)
        return True
    except Exception as e:
        logger.error("Father %s simple restart failed: %s", father.father_id, e)
        return False


async def _attempt_restart(
    db_cfg: DatabaseConfig,
    father: "FatherRegistry",
    spawn_father_func,
    procs: dict[str, asyncio.subprocess.Process] | None = None,
) -> bool:
    """Attempt to restart a managed father. Returns True if restarted."""
    cfg = _gf_cfg().father

    # Check feature flag for exponential backoff
    if not cfg.features.phase2_exponential_backoff:
        # Fallback: simple restart without backoff
        return await _simple_restart(db_cfg, father, spawn_father_func, procs)

    now = datetime.now(timezone.utc)

    # Check restart policy: max restarts per window
    if father.restart_count >= cfg.restart_max_per_window:
        if father.restart_window_start:
            # Ensure both datetimes are timezone-aware for comparison
            window_start = father.restart_window_start
            if window_start.tzinfo is None:
                window_start = window_start.replace(tzinfo=timezone.utc)
            if (now - window_start).total_seconds() < cfg.restart_window_seconds:
                logger.warning(
                    "Father %s exceeded restart limit (%d/%ds)",
                    father.father_id, cfg.restart_max_per_window, cfg.restart_window_seconds
                )
                # Mark as dead, trigger takeover
                await _mark_father_dead(db_cfg, father.father_id)
                return False
        # Window expired or no window_start - reset window
        father.restart_count = 0
        father.restart_window_start = now

    # Check max lifetime restarts
    if father.restart_count >= cfg.restart_max_lifetime:
        logger.warning(
            "Father %s exceeded max lifetime restarts (%d)",
            father.father_id, cfg.restart_max_lifetime
        )
        await _mark_father_dead(db_cfg, father.father_id)
        return False

    # Calculate backoff with jitter
    attempt = father.restart_count
    base = cfg.restart_backoff_base_seconds
    max_delay = cfg.restart_backoff_max_seconds
    multiplier = cfg.restart_backoff_multiplier
    jitter_pct = cfg.restart_jitter_pct

    delay = min(base * (multiplier ** attempt), max_delay)
    jitter = delay * jitter_pct * (secrets.randbelow(201) / 100 - 1)  # ±jitter%
    final_delay = max(0, delay + jitter)

    if attempt > 0:  # No delay on first attempt
        logger.info(
            "Father %s restart attempt %d: waiting %.1fs",
            father.father_id, attempt + 1, final_delay
        )
        await asyncio.sleep(final_delay)

    # Increment restart count on ATTEMPT (not just success)
    father.restart_count += 1
    if father.restart_count == 1:
        father.restart_window_start = now
    father.last_restart_at = now

    # Circuit breaker check before restart
    if get_circuit(f"father:{father.father_id}").is_open:
        logger.warning("Father %s circuit breaker open, skipping restart", father.father_id)
        return False

    start_time = time.time()
    try:
        await spawn_father_func(db_cfg, father.father_id, father.schema_name, None, procs)
        father_restart_attempts.labels(father_id=father.father_id, result="success").inc()
        return True
    except Exception as e:
        father_restart_attempts.labels(father_id=father.father_id, result="failed").inc()
        logger.error("Father %s restart failed: %s", father.father_id, e)
        return False
    finally:
        duration = time.time() - start_time
        father_restart_duration.labels(father_id=father.father_id).observe(duration)


async def _mark_father_dead(db_cfg: DatabaseConfig, father_id: str) -> bool:
    """Mark father as dead + trigger circuit breaker + takeover WITH RETRY."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            update(FatherRegistry)
            .where(FatherRegistry.father_id == father_id)
            .values(status="dead", is_active=False)
        )
        await session.commit()

    # Circuit breaker
    get_circuit(f"father:{father_id}").force_open()
    father_dead_total.labels(father_id=father_id).inc()

    # Trigger takeover WITH RETRY (max 3 times)
    for attempt in range(3):
        try:
            await takeover(db_cfg, father_id)
            return True
        except Exception as e:
            logger.error("Takeover attempt %d failed for %s: %s", attempt + 1, father_id, e)
            if attempt < 2:
                await asyncio.sleep(5 * (attempt + 1))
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
                # Spawn new father with auto-generated ID and schema
                spawned = await spawn_father_func(db_cfg, None, None, None)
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

        # Get bots to move - use SQLAlchemy ORM for portability
        # Query bots from dead father's schema

        # Use text() with proper quoting for cross-dialect compatibility
        bots_result = await session.execute(
            text(f'SELECT bot_id, token_encrypted, owner_telegram_id, template, status FROM "{old_schema}".bot_registry')
        )
        bots = bots_result.fetchall()
        inserted = 0
        bot_ids = []

        # For PostgreSQL, we don't need ATTACH DATABASE - schemas are in same database
        # For SQLite, we need to attach the target database
        is_sqlite = db_cfg.url.startswith("sqlite")

        if is_sqlite:
            # SQLite: attach target database
            result = await session.execute(text("PRAGMA database_list"))
            dbs = [row[1] for row in result.fetchall()]
            if tgt_schema not in dbs:
                db_url = db_cfg.url.replace("sqlite+aiosqlite:///", "")
                target_db_path = db_url.replace("integration.db", f"{tgt_schema}.db")
                await session.execute(text(f"ATTACH DATABASE '{target_db_path}' AS {tgt_schema}"))
        else:
            # PostgreSQL: schemas are in same database, just ensure target schema exists
            # The target schema should already exist from spawn_father
            pass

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
