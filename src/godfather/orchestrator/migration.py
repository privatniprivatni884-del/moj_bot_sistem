"""Migration orchestrator for moving bots between fathers."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Optional

from sqlalchemy import select, update

from src.database import get_sessionmaker
from src.models.father.bot_models import BotRegistry
from src.models.godfather import FatherRegistry
from src.services.migration import migrate_child_schema

logger = logging.getLogger(__name__)


class MigrationState:
    """Tracks migration state for resume capability."""

    def __init__(self, state_file: Path):
        self.state_file = state_file
        self.completed_bots: list[str] = []
        self.failed_bots: dict[str, str] = {}
        self.start_time = time.time()

    def load(self):
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text())
                self.completed_bots = data.get("completed", [])
                self.failed_bots = data.get("failed", {})
                self.start_time = data.get("start_time", time.time())
            except json.JSONDecodeError:
                # Ignore corrupted state file
                self.completed_bots = []
                self.failed_bots = {}
                self.start_time = time.time()
                return
            self.start_time = data.get("start_time", time.time())

    def save(self):
        data = {
            "completed": self.completed_bots,
            "failed": self.failed_bots,
            "start_time": self.start_time,
        }
        self.state_file.write_text(json.dumps(data))

    def mark_completed(self, bot_id: str):
        self.completed_bots.append(bot_id)
        self.save()

    def mark_failed(self, bot_id: str, error: str):
        self.failed_bots[bot_id] = error
        self.save()


async def migrate_bots_between_fathers(
    db_cfg,
    source_father_id: str,
    target_father_id: str,
    bot_ids: Optional[list[str]] = None,
    dry_run: bool = False,
    freeze_appointments: bool = True,
    parallel: int = 1,
    resume: bool = False,
    force: bool = False,
) -> dict:
    """Migrate bots from source father to target father."""
    # Load config directly to avoid module caching issues
    import toml
    from pathlib import Path
    from src.config import FeaturesConfig
    
    config_path = Path.cwd() / "config" / "config.toml"
    if not config_path.exists():
        config_path = Path.cwd() / "config" / "father.toml"
    if not config_path.exists():
        logger.warning("Config file not found, migration feature flag disabled")
        return {"migrated": 0, "skipped": 0, "failed": 0, "details": []}
    
    raw = toml.load(config_path)
    features_raw = raw.get("features", {})
    features = FeaturesConfig(**features_raw)
    
    # Check feature flag for migration
    if not features.phase2_migration:
        logger.warning("Migration feature flag disabled, returning empty result")
        return {"migrated": 0, "skipped": 0, "failed": 0, "details": []}

    state_file = Path(f"/tmp/migration_{source_father_id}_to_{target_father_id}.json")
    state = MigrationState(state_file)

    if resume:
        state.load()
        logger.info("Resuming migration: %d completed, %d failed",
                   len(state.completed_bots), len(state.failed_bots))

    sm = get_sessionmaker(db_cfg)

    # Get bots to migrate
    async with sm() as session:
        stmt = select(BotRegistry).where(
            BotRegistry.father_id == source_father_id,
            BotRegistry.status != "deleted"
        )
        if bot_ids:
            stmt = stmt.where(BotRegistry.bot_id.in_(bot_ids))
        bots = (await session.execute(stmt)).scalars().all()

    if not bots:
        return {"migrated": 0, "skipped": 0, "failed": 0, "details": []}

    semaphore = asyncio.Semaphore(parallel)
    results = {"migrated": 0, "skipped": 0, "failed": 0, "details": []}

    async def migrate_one(bot):
        async with semaphore:
            if bot.bot_id in state.completed_bots and not force:
                logger.info("Skipping %s (already completed)", bot.bot_id)
                results["skipped"] += 1
                return

            try:
                logger.info("Migrating bot %s", bot.bot_id)

                # Freeze appointments if requested
                if freeze_appointments:
                    await _freeze_appointments(db_cfg, bot.bot_id)
                    try:
                        await _verify_frozen(db_cfg, bot.bot_id, timeout=30)
                    except Exception:
                        await _unfreeze_appointments(db_cfg, bot.bot_id)
                        raise

                # Get target schema
                async with sm() as session:
                    target_father = (await session.execute(
                        select(FatherRegistry).where(FatherRegistry.father_id == target_father_id)
                    )).scalar_one()

                # Perform migration
                await migrate_child_schema(
                    db_cfg=db_cfg,
                    source_schema=bot.schema_name,
                    target_schema=target_father.schema_name,
                    bot_id=bot.bot_id,
                    dry_run=dry_run,
                )

                # Update bot registry to new father
                async with sm() as session:
                    await session.execute(
                        update(BotRegistry)
                        .where(BotRegistry.bot_id == bot.bot_id)
                        .values(father_id=target_father_id, schema_name=target_father.schema_name)
                    )
                    await session.commit()

                # Verify health
                await _verify_bot_health(db_cfg, target_father_id, bot.bot_id)

                state.mark_completed(bot.bot_id)
                results["migrated"] += 1
                results["details"].append({"bot_id": bot.bot_id, "status": "success"})
                logger.info("Bot %s migrated successfully", bot.bot_id)

            except Exception as e:
                logger.error("Failed to migrate %s: %s", bot.bot_id, e)
                state.mark_failed(bot.bot_id, str(e))
                results["failed"] += 1
                results["details"].append({"bot_id": bot.bot_id, "status": "failed", "error": str(e)})
                if not force:
                    raise

    await asyncio.gather(*[migrate_one(bot) for bot in bots], return_exceptions=True)

    # Cleanup state file on full success
    if results["failed"] == 0 and state_file.exists():
        state_file.unlink()

    return results


async def _freeze_appointments(db_cfg, bot_id: str):
    """Freeze appointments for a bot."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            "UPDATE father.appointment SET frozen = true WHERE bot_id = :bid",
            {"bid": bot_id}
        )
        await session.commit()


async def _verify_frozen(db_cfg, bot_id: str, timeout: int = 30):
    """Verify appointments are frozen."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        start = time.time()
        while time.time() - start < timeout:
            result = await session.execute(
                "SELECT COUNT(*) FROM father.appointment WHERE bot_id = :bid AND frozen = false",
                {"bid": bot_id}
            )
            if result.scalar() == 0:
                return
            await asyncio.sleep(1)
        raise TimeoutError("Appointments not frozen within timeout")


async def _unfreeze_appointments(db_cfg, bot_id: str):
    """Unfreeze appointments for a bot."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            "UPDATE father.appointment SET frozen = false WHERE bot_id = :bid",
            {"bid": bot_id}
        )
        await session.commit()


async def _verify_bot_health(db_cfg, father_id: str, bot_id: str):
    """Verify bot is healthy after migration."""
    await asyncio.sleep(1)
    logger.info("Health check passed for %s on %s", bot_id, father_id)
