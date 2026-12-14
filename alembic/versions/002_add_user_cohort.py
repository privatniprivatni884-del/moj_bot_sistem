"""add user cohort table

Revision ID: 002_add_user_cohort
Revises: 001_add_cohort_definition
Create Date: 2026-09-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "002_add_user_cohort"
down_revision: Union[str, Sequence[str], None] = "001_add_cohort_definition"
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
    if not conn.dialect.has_table("f_user_cohort", schema=fs):
        op.create_table(
            "f_user_cohort",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("cohort_name", sa.String(50), nullable=False),
            sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("metadata", JSONB_VARIANT, nullable=False, server_default="{}"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("user_id", name="uq_user_cohort_user"),
            schema=fs,
        )
        op.create_index("ix_f_user_cohort_cohort", "f_user_cohort", ["cohort_name"], schema=fs)
        op.create_index("ix_f_user_cohort_expires", "f_user_cohort", ["expires_at"], schema=fs,
                        postgresql_where=sa.text("expires_at IS NOT NULL"))


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.drop_index("ix_f_user_cohort_expires", table_name="f_user_cohort", schema=fs)
    op.drop_index("ix_f_user_cohort_cohort", table_name="f_user_cohort", schema=fs)
    op.drop_table("f_user_cohort", schema=fs)