"""add proactive_source to knowledge_base

Revision ID: 3c4d5e6f7a8b
Revises: 2b3c4d5e6f7a
Create Date: 2026-08-29 08:18:26.213329

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "3c4d5e6f7a8b"
down_revision: Union[str, Sequence[str], None] = "2b3c4d5e6f7a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(conn, table: str, column: str, schema: str | None) -> bool:
    """Check if a column exists in a table."""
    insp = sa.inspect(conn)
    try:
        cols = insp.get_columns(table, schema=schema)
        return any(c["name"] == column for c in cols)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    schema = None if is_sqlite else "father"

    # Idempotentno: kolona moze vec da postoji od alignment migration (c7d8e9f0a1b2)
    # koji kreira tabele iz model metadata.
    if not _column_exists(conn, "knowledge_base", "proactive_source", schema):
        with op.batch_alter_table("knowledge_base", schema=schema) as batch_op:
            batch_op.add_column(sa.Column("proactive_source", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    schema = None if is_sqlite else "father"

    if _column_exists(conn, "knowledge_base", "proactive_source", schema):
        with op.batch_alter_table("knowledge_base", schema=schema) as batch_op:
            batch_op.drop_column("proactive_source")
