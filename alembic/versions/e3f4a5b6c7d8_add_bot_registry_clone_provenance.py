"""add clone provenance columns to bot_registry

Revision ID: e3f4a5b6c7d8
Revises: d2b3c4d5e6f7
Create Date: 2026-09-30 00:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e3f4a5b6c7d8"
down_revision: Union[str, Sequence[str], None] = "d2b3c4d5e6f7"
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
    reg_schema = None if is_sqlite else "father"

    for col_name, col_def in [
        ("father_id", sa.Column("father_id", sa.String(255), nullable=True)),
        ("cloned_from", sa.Column("cloned_from", sa.String(255), nullable=True)),
    ]:
        if _column_exists(conn, "bot_registry", col_name, reg_schema):
            continue
        if is_sqlite:
            op.execute(
                f"ALTER TABLE bot_registry ADD COLUMN {col_name} "
                f"{col_def.type.compile(conn.dialect)}"
            )
        else:
            with op.batch_alter_table("bot_registry", schema=reg_schema) as batch_op:
                batch_op.add_column(col_def)


def downgrade() -> None:
    """Skida SAMO kolonu koju je ova revizija dodala (cloned_from).

    father_id se NE dira: postoji od ranije (ručni ALTER/drift) i nosi
    identitet `father1`; drop bi ga nepovratno obrisao. Revizija poseduje
    samo cloned_from.
    """
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        return
    if _column_exists(conn, "bot_registry", "cloned_from", "father"):
        with op.batch_alter_table("bot_registry", schema="father") as batch_op:
            batch_op.drop_column("cloned_from")
