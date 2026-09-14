import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def _create_f_experiments(db_path):
    """Create the f_experiments table as it exists at revision 009 (before audit trail columns)."""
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
            cross_template_enabled BOOLEAN NOT NULL DEFAULT 0,
            source_template VARCHAR(255),
            target_templates JSON,
            bridge_strategy VARCHAR(20),
            propagation_mode VARCHAR(20),
            pause_reason VARCHAR(255),
            burn_in_pulls INTEGER NOT NULL DEFAULT 10,
            exploitation_threshold FLOAT NOT NULL DEFAULT 0.95,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
    """)
    conn.commit()
    conn.close()


def test_migration_010_adds_audit_columns():
    """
    Test the 010 experiment audit trail columns migration in isolation.
    """
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_f_experiments(db_path)

        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

        command.stamp(cfg, "009_extend_cross_template_bridge")
        command.upgrade(cfg, "010_add_experiment_audit_trail")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_experiments")}
        # concluded_at already exists from earlier migration
        expected = {"created_by", "started_by", "started_at", "paused_by", "paused_at", "concluded_by"}
        assert expected <= cols, f"Missing: {expected - cols}"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
