"""add f_experiments indexes

Revision ID: a61f2fa09481
Revises: e3f4a5b6c7d8
Create Date: 2026-10-04 18:06:39.475274

"""
from typing import Sequence, Union

import sqlalchemy as sa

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


def upgrade() -> None:
    """Upgrade schema - add indexes to f_experiments and related tables."""
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    is_postgresql = op.get_bind().dialect.name == "postgresql"
    fs = None if is_sqlite else "father"
    
    # For PostgreSQL, use autocommit for CONCURRENTLY indexes
    # CREATE INDEX CONCURRENTLY cannot run inside a transaction block
    if is_postgresql:
        # Use raw SQL with autocommit for CONCURRENTLY indexes
        # CREATE INDEX CONCURRENTLY cannot run inside a transaction block
        op.execute(sa.text("CREATE UNIQUE INDEX CONCURRENTLY ix_f_experiments_name ON father.f_experiments (name)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiments_status ON father.f_experiments (status)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiments_template_status ON father.f_experiments (template, status)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiments_status_created ON father.f_experiments (status, created_at)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiments_running ON father.f_experiments (status) WHERE status = 'running'").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiment_variants_exp_id ON father.f_experiment_variants (experiment_id)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiment_assignments_exp_id ON father.f_experiment_assignments (experiment_id)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiment_events_exp_created ON father.f_experiment_events (experiment_id, created_at)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_experiment_results_exp_window ON father.f_experiment_results (experiment_id, window_days)").execution_options(autocommit=True))
        op.execute(sa.text("CREATE INDEX CONCURRENTLY ix_f_bandit_state_exp_id ON father.f_bandit_state (experiment_id)").execution_options(autocommit=True))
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