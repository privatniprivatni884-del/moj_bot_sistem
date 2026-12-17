"""add f_experiments indexes

Revision ID: a61f2fa09481
Revises: e3f4a5b6c7d8
Create Date: 2026-10-04 18:06:39.475274

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy import create_engine, inspect

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a61f2fa09481'
down_revision: Union[str, Sequence[str], None] = 'e3f4a5b6c7d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _is_postgresql() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def _table_exists(conn, table_name: str, schema: str | None = None) -> bool:
    """Check if table exists."""
    insp = inspect(conn)
    return table_name in insp.get_table_names(schema=schema)


def upgrade() -> None:
    """Upgrade schema - add indexes to f_experiments and related tables."""
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    is_postgresql = op.get_bind().dialect.name == "postgresql"
    fs = None if is_sqlite else "father"

    # Check if f_experiments table exists before creating indexes
    conn = op.get_bind()
    if not _table_exists(conn, "f_experiments", schema=fs):
        # Table doesn't exist yet - skip index creation (will be created by later migration or on next run)
        if is_postgresql:
            # Still need to commit any pending transaction
            pass
        return

    if is_postgresql:
        # CREATE INDEX CONCURRENTLY cannot run inside a transaction block.
        # Get the database URL and create a separate connection with autocommit.
        db_url = conn.engine.url.render_as_string(hide_password=False)
        
        # Create a separate engine with autocommit for CONCURRENTLY indexes
        # This avoids the transaction block issue
        autocommit_engine = create_engine(db_url, isolation_level="AUTOCOMMIT")
        try:
            with autocommit_engine.connect() as autocommit_conn:
                # Check again with autocommit connection
                if _table_exists(autocommit_conn, "f_experiments", schema=fs):
                    autocommit_conn.execute(sa.text("CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiments_name ON father.f_experiments (name)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiments_status ON father.f_experiments (status)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiments_template_status ON father.f_experiments (template, status)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiments_status_created ON father.f_experiments (status, created_at)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiments_running ON father.f_experiments (status) WHERE status = 'running'"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiment_variants_exp_id ON father.f_experiment_variants (experiment_id)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiment_assignments_exp_id ON father.f_experiment_assignments (experiment_id)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiment_events_exp_created ON father.f_experiment_events (experiment_id, created_at)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_experiment_results_exp_window ON father.f_experiment_results (experiment_id, window_days)"))
                    autocommit_conn.execute(sa.text("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_f_bandit_state_exp_id ON father.f_bandit_state (experiment_id)"))
        finally:
            autocommit_engine.dispose()
    else:
        # SQLite: use regular op.create_index
        op.create_index("ix_f_experiments_name", "f_experiments", ["name"], unique=True, schema=fs)
        op.create_index("ix_f_experiments_status", "f_experiments", ["status"], schema=fs)
        op.create_index("ix_f_experiments_template_status", "f_experiments", ["template", "status"], schema=fs)
        op.create_index("ix_f_experiments_status_created", "f_experiments", ["status", "created_at"], schema=fs)
        op.create_index(
            "ix_f_experiments_running",
            "f_experiments",
            ["status"],
            schema=fs,
            postgresql_where=sa.text("status = 'running'"),
        )
        op.create_index("ix_f_experiment_variants_exp_id", "f_experiment_variants", ["experiment_id"], schema=fs)
        op.create_index("ix_f_experiment_assignments_exp_id", "f_experiment_assignments", ["experiment_id"], schema=fs)
        op.create_index("ix_f_experiment_events_exp_created", "f_experiment_events", ["experiment_id", "created_at"], schema=fs)
        op.create_index("ix_f_experiment_results_exp_window", "f_experiment_results", ["experiment_id", "window_days"], schema=fs)
        op.create_index("ix_f_bandit_state_exp_id", "f_bandit_state", ["experiment_id"], schema=fs)


def downgrade() -> None:
    """Downgrade schema - drop indexes."""
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    fs = None if is_sqlite else "father"

    op.drop_index("ix_f_bandit_state_exp_id", table_name="f_bandit_state", schema=fs)
    op.drop_index("ix_f_experiment_results_exp_window", table_name="f_experiment_results", schema=fs)
    op.drop_index("ix_f_experiment_events_exp_created", table_name="f_experiment_events", schema=fs)
    op.drop_index("ix_f_experiment_assignments_exp_id", table_name="f_experiment_assignments", schema=fs)
    op.drop_index("ix_f_experiment_variants_exp_id", table_name="f_experiment_variants", schema=fs)
    op.drop_index("ix_f_experiments_running", table_name="f_experiments", schema=fs)
    op.drop_index("ix_f_experiments_status_created", table_name="f_experiments", schema=fs)
    op.drop_index("ix_f_experiments_template_status", table_name="f_experiments", schema=fs)
    op.drop_index("ix_f_experiments_status", table_name="f_experiments", schema=fs)
    op.drop_index("ix_f_experiments_name", table_name="f_experiments", schema=fs)