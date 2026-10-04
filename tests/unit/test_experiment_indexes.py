import os
import re
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

MIGRATION_FILE = "alembic/versions/a61f2fa09481_add_f_experiments_indexes.py"


def _get_migration_revisions():
    """Extract revision and down_revision from migration file."""
    with open(MIGRATION_FILE, "r") as f:
        content = f.read()
    revision_match = re.search(r"revision:\s*str\s*=\s*['\"]([^'\"]+)['\"]", content)
    down_revision_match = re.search(r"down_revision:\s*Union\[[^\]]+\]\s*=\s*['\"]([^'\"]+)['\"]", content)
    revision = revision_match.group(1) if revision_match else "a61f2fa09481"
    down_revision = down_revision_match.group(1) if down_revision_match else "e3f4a5b6c7d8"
    return revision, down_revision


def _create_f_experiments_and_related(db_path):
    """Create f_experiments and related tables as they exist before indexes migration."""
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
            summary JSON,
            created_by VARCHAR(50),
            started_by VARCHAR(50),
            started_at DATETIME,
            paused_by VARCHAR(50),
            paused_at DATETIME,
            concluded_by VARCHAR(50),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );

        CREATE TABLE f_experiment_variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            name VARCHAR(100) NOT NULL,
            config JSON NOT NULL DEFAULT '{}',
            weight FLOAT NOT NULL DEFAULT 1.0,
            is_control BOOLEAN NOT NULL DEFAULT 0,
            bandit_reward_type VARCHAR(50),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );

        CREATE TABLE f_experiment_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            assignment_type VARCHAR(20) NOT NULL,
            assignment_key VARCHAR(255) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );

        CREATE TABLE f_experiment_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            event_type VARCHAR(50) NOT NULL,
            assignment_key VARCHAR(255),
            payload JSON,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );

        CREATE TABLE f_experiment_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            window_days INTEGER NOT NULL,
            sample_size INTEGER NOT NULL DEFAULT 0,
            question_reduction_rate FLOAT,
            p_value FLOAT,
            outcome_status VARCHAR(20),
            cost_per_interaction FLOAT,
            tokens_per_interaction FLOAT,
            success_rate FLOAT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );

        CREATE TABLE f_bandit_state (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            alpha FLOAT NOT NULL DEFAULT 1.0,
            beta FLOAT NOT NULL DEFAULT 1.0,
            pulls INTEGER NOT NULL DEFAULT 0,
            rewards FLOAT NOT NULL DEFAULT 0.0,
            mu FLOAT NOT NULL DEFAULT 0.0,
            sigma2 FLOAT NOT NULL DEFAULT 1.0,
            n_obs INTEGER NOT NULL DEFAULT 0,
            ucb_sum_rewards FLOAT NOT NULL DEFAULT 0.0,
            ucb_n_pulls INTEGER NOT NULL DEFAULT 0,
            contextual_A JSON,
            contextual_b JSON,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
    """)
    conn.commit()
    conn.close()


def test_f_experiments_indexes_exist():
    """Verify all required indexes exist on f_experiments table."""
    revision, down_revision = _get_migration_revisions()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_f_experiments_and_related(db_path)

        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

        command.stamp(cfg, down_revision)
        command.upgrade(cfg, revision)

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        indexes = insp.get_indexes("f_experiments")
        index_names = {idx["name"] for idx in indexes}

        expected_indexes = {
            "ix_f_experiments_name",
            "ix_f_experiments_status",
            "ix_f_experiments_template_status",
            "ix_f_experiments_status_created",
            "ix_f_experiments_running",
        }
        assert expected_indexes <= index_names, f"Missing indexes on f_experiments: {expected_indexes - index_names}"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)


def test_fk_indexes_on_related_tables():
    """Verify FK indexes on experiment_variants, assignments, events, results, bandit_state."""
    revision, down_revision = _get_migration_revisions()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_f_experiments_and_related(db_path)

        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

        command.stamp(cfg, down_revision)
        command.upgrade(cfg, revision)

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        # Check f_experiment_variants index on experiment_id
        indexes = insp.get_indexes("f_experiment_variants")
        index_names = {idx["name"] for idx in indexes}
        assert "ix_f_experiment_variants_exp_id" in index_names, "Missing ix_f_experiment_variants_exp_id"

        # Check f_experiment_assignments index on experiment_id
        indexes = insp.get_indexes("f_experiment_assignments")
        index_names = {idx["name"] for idx in indexes}
        assert "ix_f_experiment_assignments_exp_id" in index_names, "Missing ix_f_experiment_assignments_exp_id"

        # Check f_experiment_events index on experiment_id, created_at
        indexes = insp.get_indexes("f_experiment_events")
        index_names = {idx["name"] for idx in indexes}
        assert "ix_f_experiment_events_exp_created" in index_names, "Missing ix_f_experiment_events_exp_created"

        # Check f_experiment_results index on experiment_id, window_days
        indexes = insp.get_indexes("f_experiment_results")
        index_names = {idx["name"] for idx in indexes}
        assert "ix_f_experiment_results_exp_window" in index_names, "Missing ix_f_experiment_results_exp_window"

        # Check f_bandit_state index on experiment_id
        indexes = insp.get_indexes("f_bandit_state")
        index_names = {idx["name"] for idx in indexes}
        assert "ix_f_bandit_state_exp_id" in index_names, "Missing ix_f_bandit_state_exp_id"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)


def test_partial_index_running():
    """Verify partial index on status='running'."""
    revision, down_revision = _get_migration_revisions()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_f_experiments_and_related(db_path)

        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")

        command.stamp(cfg, down_revision)
        command.upgrade(cfg, revision)

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        # Check partial index exists
        indexes = insp.get_indexes("f_experiments")
        index_names = {idx["name"] for idx in indexes}
        assert "ix_f_experiments_running" in index_names, "Missing partial index ix_f_experiments_running"

        # For SQLite, check the index has the status column (partial index not natively supported)
        running_idx = next((idx for idx in indexes if idx["name"] == "ix_f_experiments_running"), None)
        assert running_idx is not None
        assert "status" in running_idx["column_names"]

        # For PostgreSQL, verify the WHERE clause exists
        # We can't easily test this with SQLite, but we verify the migration generates correct SQL
        migration_content = open(MIGRATION_FILE).read()
        assert "WHERE status = 'running'" in migration_content, "Migration missing WHERE clause for partial index"
        assert "CONCURRENTLY" in migration_content, "Migration missing CONCURRENTLY for partial index"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
