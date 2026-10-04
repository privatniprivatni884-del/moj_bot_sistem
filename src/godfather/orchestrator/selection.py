"""Father instance selection logic."""

from __future__ import annotations

import asyncio
import math
import socket

from prometheus_client import Counter, Histogram
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

import src.database as database
from src.config import DatabaseConfig
from src.godfather.orchestrator.helpers import _api_url, _gf_cfg, _safe_schema
from src.models.father import FATHER_SCHEMA
from src.models.godfather import FatherRegistry

# Prometheus metrics
father_pick_duration = Histogram(
    "father_pick_duration_seconds", "Father pick duration", ["result"]
)
father_pick_lock_wait = Histogram("father_pick_lock_wait_seconds", "Father pick lock wait time")
father_capacity_warnings = Counter(
    "father_capacity_warnings_total", "Father capacity warnings", ["father_id"]
)


async def _emit_capacity_warning_metric(father_id: str, count: int, max_bots: int) -> None:
    """Emit Prometheus metric and log warning for father at >=80% capacity."""
    father_capacity_warnings.labels(father_id=father_id).inc()
    from src.godfather.orchestrator.helpers import logger
    logger.warning(
        "Father %s at %d%% capacity (%d/%d)",
        father_id,
        int(count / max_bots * 100),
        count,
        max_bots,
    )


async def pick_father(db_cfg: DatabaseConfig) -> tuple[str, str, str] | None:
    """Aktivni father sa najmanje botova ispod limita → (id, api_url, schema).

    Uses FOR UPDATE SKIP LOCKED to prevent race conditions when multiple
    concurrent requests try to pick the same father. Implements retry logic
    with configurable attempts and delay on lock timeout.
    """
    import time
    start_time = time.monotonic()
    result_label = "success"

    try:
        cfg = _gf_cfg()
        max_bots = cfg.godfather.max_bots_per_father
        warning_threshold = math.ceil(
            max_bots * cfg.godfather.warning_utilization_pct / 100
        )

        fs_cfg = cfg.godfather.father_selection
        use_for_update = fs_cfg.use_select_for_update
        skip_locked = fs_cfg.skip_locked
        retry_attempts = fs_cfg.retry_attempts
        retry_delay = fs_cfg.retry_delay_ms / 1000.0

        sm = database.get_sessionmaker(db_cfg)

        for attempt in range(retry_attempts):
            try:
                async with sm() as session:
                    stmt = select(FatherRegistry).where(
                        FatherRegistry.is_active.is_(True),
                        FatherRegistry.status.in_(("active", "starting")),
                    )
                    if use_for_update:
                        stmt = stmt.with_for_update(
                            skip_locked=skip_locked,
                            nowait=False,
                        )

                    rows = (await session.execute(stmt)).scalars().all()

                    best: tuple[str, str, str] | None = None
                    best_count = -1

                    for row in rows:
                        schema = _safe_schema(row.schema_name or FATHER_SCHEMA)
                        count = (
                            await session.execute(
                                text(f'SELECT COUNT(*) FROM "{schema}".bot_registry')
                            )
                        ).scalar_one()

                        if count >= warning_threshold:
                            await _emit_capacity_warning_metric(
                                row.father_id, count, max_bots
                            )

                        if count >= max_bots:
                            continue
                        if best is None or count < best_count:
                            best = (row.father_id, _api_url(row), schema)
                            best_count = count

                    return best

            except OperationalError as e:
                if "lock" in str(e).lower() or "timeout" in str(e).lower():
                    if attempt < retry_attempts - 1:
                        await asyncio.sleep(retry_delay)
                        continue
                raise

        return None

    except Exception:
        result_label = "error"
        raise
    finally:
        duration = time.monotonic() - start_time
        father_pick_duration.labels(result=result_label).observe(duration)


def _free_port(start: int = 8001) -> int:
    port = start
    while True:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return port
        except OSError:
            port += 1
