import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def _create_f_cross_bot_experiment(db_path):
    """Create the f_cross_bot_experiment child table (schema=None for SQLite)."""
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_cross_bot_experiment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            template VARCHAR(255) NOT NULL,
            name VARCHAR(255) NOT NULL,
            description TEXT,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            variant_config JSON NOT NULL DEFAULT '{}',
            traffic_allocation JSON NOT NULL DEFAULT '{}',
            started_at DATETIME,
            ended_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            UNIQUE(template, name)
        );
        CREATE INDEX ix_cross_bot_experiment_template ON f_cross_bot_experiment(template);
    """)
    conn.commit()
    conn.close()


def test_cross_bot_experiment_link_migration():
    """
    Test the 007 cross-bot experiment link-columns migration in isolation.

    The full migration chain has pre-existing SQLite issues (the table-creating
    migration e2f3a4b5c6d7 lies behind a broken alignment migration), so follow
    the repo convention: manually create the child table, stamp at the previous
    revision, then apply only the migration under test.
    """
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_f_cross_bot_experiment(db_path)

        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

        command.stamp(cfg, "006_add_cross_bot_experiment_entry")
        command.upgrade(cfg, "007_extend_cross_bot_experiment")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_cross_bot_experiment")}
        assert "source_experiment_id" in cols, "Missing source_experiment_id column"
        assert "bridge_id" in cols, "Missing bridge_id column"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
