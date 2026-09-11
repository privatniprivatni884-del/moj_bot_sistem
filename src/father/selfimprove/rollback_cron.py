"""Auto-rollback cron entry point (SI-6/7-v1-2, §9).

Run hourly via cron/systemd to check and rollback underperforming variants.
"""
from __future__ import annotations

import asyncio
import logging
import sys

from src.config import DatabaseConfig
from src.father.selfimprove.optimizer_ops import auto_rollback_check

logger = logging.getLogger(__name__)


async def main():
    """Main cron entry point."""
    # Load database config from environment
    import os

    db_cfg = DatabaseConfig(
        url=os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///test.db"),
        db_schema=os.environ.get("DATABASE_SCHEMA", "father"),
    )

    logger.info("Starting auto-rollback check")
    try:
        result = await auto_rollback_check(db_cfg)
        logger.info("Auto-rollback check completed: %s", result)
        if result.get("rolled_back", 0) > 0:
            logger.warning("Rolled back %d variant(s)", result["rolled_back"])
        return 0
    except Exception as e:
        logger.exception("Auto-rollback check failed: %s", e)
        return 1


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    sys.exit(asyncio.run(main()))
