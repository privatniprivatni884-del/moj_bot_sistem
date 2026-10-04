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
    return op.get_context().dialect.name == "sqlite"


def _is_postgresql() -> bool:
    return op.get_context().dialect.name == "postgresql"


def upgrade() -> None:
    """Upgrade schema - add indexes to f_experiments and related tables."""
    fs = None if _is_sqlite() else "father"
    concurrently = _is_postgresql()

    # f_experiments indexes
    op.create_index("ix_f_experiments_name", "f_experiments", ["name"], unique=True, schema=fs, postgresql_concurrently=concurrently)
    op.create_index("ix_f_experiments_status", "f_experiments", ["status"], schema=fs, postgresql_concurrently=concurrently)
    op.create_index("ix_f_experiments_template_status", "f_experiments", ["template", "status"], schema=fs, postgresql_concurrently=concurrently)
    op.create_index("ix_f_experiments_status_created", "f_experiments", ["status", "created_at"], schema=fs, postgresql_concurrently=concurrently)

    # Partial index on status='running' - use raw SQL for CONCURRENTLY with WHERE clause
    if concurrently:
        op.execute("CREATE INDEX CONCURRENTLY ix_f_experiments_running ON father.f_experiments (status) WHERE status = 'running'")
    else:
        op.create_index(
            "ix_f_experiments_running",
            "f_experiments",
            ["status"],
            schema=fs,
            postgresql_where=sa.text("status = 'running'"),
        )

    # f_experiment_variants index
    op.create_index("ix_f_experiment_variants_exp_id", "f_experiment_variants", ["experiment_id"], schema=fs, postgresql_concurrently=concurrently)

    # f_experiment_assignments index
    op.create_index("ix_f_experiment_assignments_exp_id", "f_experiment_assignments", ["experiment_id"], schema=fs, postgresql_concurrently=concurrently)

    # f_experiment_events index
    op.create_index("ix_f_experiment_events_exp_created", "f_experiment_events", ["experiment_id", "created_at"], schema=fs, postgresql_concurrently=concurrently)

    # f_experiment_results index
    op.create_index("ix_f_experiment_results_exp_window", "f_experiment_results", ["experiment_id", "window_days"], schema=fs, postgresql_concurrently=concurrently)

    # f_bandit_state index
    op.create_index("ix_f_bandit_state_exp_id", "f_bandit_state", ["experiment_id"], schema=fs, postgresql_concurrently=concurrently)


def downgrade() -> None:
    """Downgrade schema - drop indexes."""
    fs = None if _is_sqlite() else "father"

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
