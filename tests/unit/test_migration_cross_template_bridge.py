import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def _create_f_cross_template_bridge(db_path):
    """Create the f_cross_template_bridge table as it exists before migration 009."""
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_cross_template_bridge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_template VARCHAR(255) NOT NULL,
            target_template VARCHAR(255) NOT NULL,
            industry_category VARCHAR(100) NOT NULL,
            similarity_score FLOAT NOT NULL,
            kb_entries_bridged INTEGER NOT NULL DEFAULT 0,
            source_template_version VARCHAR(50),
            target_template_version VARCHAR(50),
            canary_percentage FLOAT NOT NULL DEFAULT 0.0,
            canary_active_at DATETIME,
            status VARCHAR(20) NOT NULL DEFAULT 'paused',
            last_bridge_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            UNIQUE(source_template, target_template)
        );
        CREATE INDEX ix_cross_template_bridge_source ON f_cross_template_bridge(source_template);
        CREATE INDEX ix_cross_template_bridge_target ON f_cross_template_bridge(target_template);
        CREATE INDEX ix_cross_template_bridge_category ON f_cross_template_bridge(industry_category);
    """)
    conn.commit()
    conn.close()


def test_cross_template_bridge_migration():
    """
    Test the 009 capacity/guardrail columns migration in isolation.

    The full migration chain has pre-existing SQLite issues, so follow
    the repo convention: manually create the parent table, stamp at the
    previous revision, then apply only the migration under test.
    """
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_f_cross_template_bridge(db_path)

        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

        command.stamp(cfg, "008_extend_experiment_cross_template")
        command.upgrade(cfg, "009_extend_cross_template_bridge")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_cross_template_bridge")}
        expected = {"max_concurrent_experiments", "max_rps", "current_experiments",
                    "current_rps", "last_rps_reset", "guardrail_cost_multiplier",
                    "guardrail_outcome_p_threshold", "guardrail_enabled",
                    "guardrail_paused_at", "guardrail_pause_reason",
                    "guardrail_pause_metadata", "last_propagated_at", "ab_experiments_running"}
        assert expected <= cols, f"Missing: {expected - cols}"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
