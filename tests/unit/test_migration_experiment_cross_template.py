import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def _create_f_experiments(db_path):
    """Create the f_experiments table (schema=None for SQLite) as it exists at revision 007."""
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_experiments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(255) NOT NULL,
            description TEXT DEFAULT '',
            template VARCHAR(255),
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            variant_type VARCHAR(20) NOT NULL,
            traffic_allocation JSON NOT NULL DEFAULT '{}',
            holdout_percentage FLOAT NOT NULL DEFAULT 0.05,
            ramp_config JSON,
            guardrail_config JSON,
            sequential_config JSON,
            winner_variant_id INTEGER,
            concluded_at DATETIME,
            bandit_enabled BOOLEAN NOT NULL DEFAULT 0,
            bandit_type VARCHAR(20),
            bandit_config JSON,
            bandit_reward_type VARCHAR(50),
            cohort_enabled BOOLEAN NOT NULL DEFAULT 0,
            cohort_allocation JSON,
            assignment_ttl_days INTEGER,
            cohort_consistency BOOLEAN NOT NULL DEFAULT 1,
            burn_in_pulls INTEGER NOT NULL DEFAULT 10,
            exploitation_threshold FLOAT NOT NULL DEFAULT 0.95,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
    """)
    conn.commit()
    conn.close()


def test_experiment_cross_template_migration():
    """
    Test the 008 experiment cross-template columns migration in isolation.

    The full migration chain has pre-existing SQLite issues (the table-creating
    migration b1c2d3e4f5a6 lies behind a broken alignment migration), so follow
    the repo convention: manually create the f_experiments table, stamp at the
    previous revision, then apply only the migration under test.
    """
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_f_experiments(db_path)

        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

        command.stamp(cfg, "007_extend_cross_bot_experiment")
        command.upgrade(cfg, "008_extend_experiment_cross_template")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_experiments")}
        expected = {"cross_template_enabled", "source_template", "target_templates",
                    "bridge_strategy", "propagation_mode", "pause_reason"}
        assert expected <= cols, f"Missing: {expected - cols}"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
