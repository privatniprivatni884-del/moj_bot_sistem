"""add cohort definition table

Revision ID: 001_add_cohort_definition
Revises: 7779407142b1
Create Date: 2026-09-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "001_add_cohort_definition"
down_revision: Union[str, Sequence[str], None] = "7779407142b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"
JSONB_VARIANT = postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def _table_exists(conn, table: str) -> bool:
    """True if the table already exists (father schema on PG, plain on sqlite)."""
    is_sqlite = conn.dialect.name == "sqlite"
    insp = sa.inspect(conn)
    try:
        if is_sqlite:
            return table in insp.get_table_names()
        return table in insp.get_table_names(schema=FATHER_SCHEMA)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    fs = None if is_sqlite else FATHER_SCHEMA

    # Idempotentno: tabelu moze vec da je kreirao alignment migration (c7d8e9f0a1b2)
    # iz model metadata — preskoci ako postoji.
    if not _table_exists(conn, "f_cohort_definition"):
        op.create_table(
            "f_cohort_definition",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("name", sa.String(50), nullable=False),
            sa.Column("display_name", sa.String(100), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("priority", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("criteria", JSONB_VARIANT, nullable=False, server_default="{}"),
            sa.Column("reeval_cron", sa.String(50), nullable=True),
            sa.Column("reeval_trigger", JSONB_VARIANT, nullable=False, server_default="{}"),
            sa.Column("assignment_ttl_days", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name", name="uq_cohort_definition_name"),
            schema=fs,
        )
        op.create_index("ix_f_cohort_definition_priority", "f_cohort_definition", ["priority"], schema=fs)


def downgrade() -> None:
    fs = None if _is_sqlite() else FATHER_SCHEMA
    op.drop_index("ix_f_cohort_definition_priority", table_name="f_cohort_definition", schema=fs)
    op.drop_table("f_cohort_definition", schema=fs)
