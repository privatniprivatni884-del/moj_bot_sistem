from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from src.config import DatabaseConfig
from src.services.timezone import now_aware

if TYPE_CHECKING:
    from collections.abc import Iterator

logger = logging.getLogger(__name__)

BACKUP_DIR = Path("backups")


def _ensure_backup_dir() -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)


def _pg_dump_env(db: DatabaseConfig) -> Iterator[tuple[str, str]]:
    yield "PGPASSWORD", db.password
    yield "PGHOST", db.host
    yield "PGPORT", str(db.port)
    yield "PGUSER", db.user
    yield "PGDATABASE", db.database


def _schema_name(bot_id: str) -> str:
    return bot_id.replace("-", "_")


def create_backup(db: DatabaseConfig) -> Path:
    _ensure_backup_dir()
    timestamp = now_aware().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"backup_{timestamp}.sql"

    cmd = [
        "pg_dump",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-privileges",
        f"--schema={db.db_schema}",
    ]

    full_env = {**dict(_pg_dump_env(db)), "PATH": "/usr/bin:/bin"}
    logger.info("Running backup to %s", backup_path)
    with open(backup_path, "w") as f:
        subprocess.run(cmd, env=full_env, check=True, stdout=f, text=True)

    logger.info("Backup created: %s (%d bytes)", backup_path, backup_path.stat().st_size)
    return backup_path


def backup_schema(db: DatabaseConfig, schema: str, label: str = "") -> Path:
    _ensure_backup_dir()
    timestamp = now_aware().strftime("%Y%m%d_%H%M%S")
    label_part = f"_{label}" if label else ""
    backup_path = BACKUP_DIR / f"backup_{schema}{label_part}_{timestamp}.sql"

    cmd = [
        "pg_dump",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-privileges",
        f"--schema={schema}",
    ]

    full_env = {**dict(_pg_dump_env(db)), "PATH": "/usr/bin:/bin"}
    logger.info("Running backup of schema %s to %s", schema, backup_path)
    with open(backup_path, "w") as f:
        subprocess.run(cmd, env=full_env, check=True, stdout=f, text=True)

    logger.info("Backup created: %s (%d bytes)", backup_path, backup_path.stat().st_size)
    return backup_path
