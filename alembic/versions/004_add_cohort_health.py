"""add cohort health table

Revision ID: 004_add_cohort_health
Revises: 003_add_user_cohort_history
Create Date: 2026-09-04

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "004_add_cohort_health"
down_revision: Union[str, Sequence[str], None] = "003_add_user_cohort_history"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _table_exists(conn, table: str, schema: str | None = None) -> bool:
    """Check if table exists."""
    insp = sa.inspect(op.get_bind())
    try:
        return table in insp.get_table_names(schema=schema)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    fs = None if is_sqlite else "father"

    # Idempotent: check if table already exists (created by alignment migration)
    if not op.get_bind().dialect.has_table("f_cohort_health", schema=fs):
        op.create_table(
            "f_cohort_health",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("cohort_name", sa.String(50), nullable=False),
            sa.Column("measured_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("total_users", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("active_users", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("new_users_24h", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("churned_users_24h", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("assignment_stability_pct", sa.Float(), nullable=True),
            sa.Column("drift_rate_24h", sa.Float(), nullable=True),
            sa.Column("reeval_triggered_24h", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("drift_alert", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("size_alert", sa.Boolean(), nullable=False, server_default="false"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("cohort_name", "measured_at", name="uq_cohort_health_cohort_time"),
            schema=fs,
        )
        op.create_index("ix_f_cohort_health_cohort", "f_cohort_health", ["cohort_name"], schema=fs)
        op.create_index("ix_f_cohort_health_measured", "f_cohort_health", ["measured_at"], schema=fs)


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.drop_index("ix_f_cohort_health_measured", table_name="f_cohort_health", schema=fs)
    op.drop_index("ix_f_cohort_health_cohort", table_name="f_cohort_health", schema=fs)
    op.drop_table("f_cohort_health", schema=fs)