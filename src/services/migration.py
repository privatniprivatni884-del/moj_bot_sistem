"""Migration service for moving child bots between fathers."""

from __future__ import annotations

import logging
import toml
from pathlib import Path

from src.config import FeaturesConfig
from src.services.clone_plan import plan_clone as build_clone_plan
from src.services.data_clone import copy_data_between_schemas

logger = logging.getLogger(__name__)


async def migrate_child_schema(db_cfg, source_schema: str, target_schema: str, bot_id: str, dry_run: bool = False):
    """Migrate a child bot's data from source father to target father."""
    # Load config directly to avoid module caching issues
    config_path = Path.cwd() / "config" / "config.toml"
    if not config_path.exists():
        config_path = Path.cwd() / "config" / "father.toml"
    if not config_path.exists():
        logger.warning("Config file not found, migration feature flag disabled")
        return {"migrated_tables": [], "rows": {}, "progress": {"tables_done": 0, "total": 0, "current": None}, "dry_run": True}
    
    raw = toml.load(config_path)
    features_raw = raw.get("features", {})
    features = FeaturesConfig(**features_raw)
    
    # Check feature flag for migration
    if not features.phase2_migration:
        logger.warning("Migration feature flag disabled, returning empty result")
        return {"migrated_tables": [], "rows": {}, "progress": {"tables_done": 0, "total": 0, "current": None}, "dry_run": True}

    plan = await build_clone_plan(db_cfg, source_schema, target_schema, bot_id)

    if dry_run:
        return {
            "plan": plan,
            "tables": len(plan.copy_order),
            "dry_run": True,
        }

    progress = {"tables_done": 0, "total": len(plan.copy_order), "current": None}

    async def progress_callback(table_name: str, rows_copied: int):
        progress["tables_done"] += 1
        progress["current"] = table_name

    result = await copy_data_between_schemas(
        conn=None,
        plan=plan,
        source_schema=source_schema,
        target_schema=target_schema,
        progress_callback=progress_callback,
    )

    return {
        "migrated_tables": result.tables,
        "rows": result.row_counts,
        "progress": progress,
    }
