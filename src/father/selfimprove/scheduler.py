# src/father/selfimprove/scheduler.py
"""Daily cron job for outcome measurement."""

from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.father.selfimprove.alerts import check_negative_outcomes, try_auto_rollback
from src.father.selfimprove.outcome_tracker import (
    get_decisions_ready_for_measurement,
    get_windows,
    measure_outcome,
)

logger = logging.getLogger(__name__)

__all__ = ["daily_outcome_job"]


async def daily_outcome_job(db_cfg: DatabaseConfig | None = None) -> dict:
    """Run daily outcome measurements for all applied decisions.

    Returns summary dict with counts per window.
    """
    windows = get_windows()
    summary: dict[str, int] = {"measured": 0, "skipped": 0, "errors": 0}

    for window in windows:
        try:
            decisions = await get_decisions_ready_for_measurement(window, db_cfg=db_cfg)
            for d in decisions:
                try:
                    m = await measure_outcome(d.id, window, db_cfg=db_cfg)
                    if m:
                        summary["measured"] += 1
                    else:
                        summary["skipped"] += 1
                except Exception:
                    logger.exception("Error measuring decision %d window %d", d.id, window)
                    summary["errors"] += 1
        except Exception:
            logger.exception("Error getting decisions for window %d", window)
            summary["errors"] += 1

    # Check for negative outcomes and alert
    try:
        alerts = await check_negative_outcomes(db_cfg=db_cfg)
        if alerts:
            logger.warning("Found %d negative outcome alerts", len(alerts))
            for alert in alerts:
                await try_auto_rollback(alert["decision_id"], db_cfg=db_cfg)
    except Exception:
        logger.exception("Error checking negative outcomes")

    logger.info("Daily outcome job complete: %s", summary)
    return summary
