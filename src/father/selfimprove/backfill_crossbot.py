"""Optional backfill of cross-bot patterns from existing QuestionLog."""

from __future__ import annotations

import logging

from src.father.selfimprove.crossbot_mining import mine_patterns
from src.father.selfimprove.missing_service_detector import detect_missing_services

logger = logging.getLogger(__name__)

__all__ = ["run_backfill"]


async def run_backfill(templates: list[str], db_cfg) -> dict:
    """Run mining + missing-service detection for given templates using a long window."""
    out = {}
    for template in templates:
        try:
            patterns = await mine_patterns(template, window_days=90, db_cfg=db_cfg)
            missing = await detect_missing_services(template, window_days=90, db_cfg=db_cfg)
            out[template] = {
                "patterns": len(patterns),
                "missing_services": len(missing),
                "error": False,
            }
        except Exception:
            logger.exception("Backfill failed for %s", template)
            out[template] = {"patterns": 0, "missing_services": 0, "error": True}
    return out
