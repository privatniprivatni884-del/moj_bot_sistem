"""add user cohort history table

Revision ID: 003_add_user_cohort_history
Revises: 002_add_user_cohort
Create Date: 2026-09-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "003_add_user_cohort_history"
down_revision: Union[str, Sequence[str], None] = "002_add_user_cohort"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB_VARIANT = postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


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

    # Idempotent: check if table already exists
    if not conn.dialect.has_table("f_user_cohort_history", schema=fs):
        op.create_table(
            "f_user_cohort_history",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("old_cohort", sa.String(50), nullable=True),
            sa.Column("new_cohort", sa.String(50), nullable=False),
            sa.Column("reason", sa.String(100), nullable=False),
            sa.Column("changed_by", sa.String(50), nullable=False, server_default="system"),
            sa.Column("metadata", JSONB_VARIANT, nullable=False, server_default="{}"),
            sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            schema=fs,
        )
        op.create_index("ix_f_user_cohort_history_user", "f_user_cohort_history", ["user_id"], schema=fs)
        op.create_index("ix_f_user_cohort_history_changed", "f_user_cohort_history", ["changed_at"], schema=fs)


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.drop_index("ix_f_user_cohort_history_changed", table_name="f_user_cohort_history", schema=fs)
    op.drop_index("ix_f_user_cohort_history_user", table_name="f_user_cohort_history", schema=fs)
    op.drop_table("f_user_cohort_history", schema=fs)