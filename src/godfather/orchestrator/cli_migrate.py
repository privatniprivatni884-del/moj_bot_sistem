#!/usr/bin/env python3
"""CLI tool for migrating bots between fathers."""

import argparse
import asyncio
import logging
import sys

from src.config import DatabaseConfig, load_config
from src.database import get_engine
from src.godfather.orchestrator.migration import migrate_bots_between_fathers

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def main():
    parser = argparse.ArgumentParser(description="Migrate bots between fathers")
    parser.add_argument("--source", required=True, help="Source father ID")
    parser.add_argument("--target", required=True, help="Target father ID")
    parser.add_argument("--bots", nargs="+", help="Specific bot IDs to migrate")
    parser.add_argument("--dry-run", action="store_true", help="Show plan without executing")
    parser.add_argument("--no-freeze", action="store_true", help="Don't freeze appointments")
    parser.add_argument("--verify-only", action="store_true", help="Only verify target health")
    parser.add_argument("--parallel", type=int, default=1, help="Parallel migrations")
    parser.add_argument("--resume", action="store_true", help="Resume from previous state")
    parser.add_argument("--force", action="store_true", help="Force overwrite/skip completed")

    args = parser.parse_args()

    # Load database config
    cfg = load_config("config")
    db_cfg = DatabaseConfig(
        host=cfg.database.host,
        port=cfg.database.port,
        user=cfg.database.user,
        password=cfg.database.password,
        database=cfg.database.database,
        db_schema="godfather",
    )

    # Initialize engine
    engine = get_engine(db_cfg)

    try:
        result = await migrate_bots_between_fathers(
            db_cfg=db_cfg,
            source_father_id=args.source,
            target_father_id=args.target,
            bot_ids=args.bots,
            dry_run=args.dry_run,
            freeze_appointments=not args.no_freeze,
            parallel=args.parallel,
            resume=args.resume,
            force=args.force,
        )

        print("\n=== Migration Result ===")
        print(f"Migrated: {result['migrated']}")
        print(f"Skipped:  {result['skipped']}")
        print(f"Failed:   {result['failed']}")

        for detail in result["details"]:
            print(f"  {detail['bot_id']}: {detail['status']}", end="")
            if detail["status"] == "failed":
                print(f" - {detail.get('error', 'unknown')}")
            else:
                print()

        if result["failed"] > 0 and not args.force:
            sys.exit(1)

    except Exception:
        logger.exception("Migration failed")
        sys.exit(1)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
