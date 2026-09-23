"""add cross bot registry and knowledge base columns

Revision ID: b0a1c2d3e4f5
Revises: a9b8c7d6e5f4
Create Date: 2026-08-29 10:05:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b0a1c2d3e4f5"
down_revision: Union[str, Sequence[str], None] = "a9b8c7d6e5f4"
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
    kb_schema = None if is_sqlite else "father"

    # Idempotentno: kolone mogu već da postoje od alignment migration (c7d8e9f0a1b2)
    # koji kreira tabele iz model metadata.

    # bot_registry kolone
    for col_name, col_def in [
        ("cross_learning_enabled", sa.Column("cross_learning_enabled", sa.Boolean(), nullable=False, server_default=sa.true())),
        ("industry_category", sa.Column("industry_category", sa.String(100), nullable=True)),
    ]:
        if not _column_exists(conn, "bot_registry", col_name, reg_schema):
            if is_sqlite:
                # Use raw ALTER TABLE for SQLite to avoid batch_alter_table circular dependency
                op.execute(f'ALTER TABLE bot_registry ADD COLUMN {col_name} {col_def.type.compile(conn.dialect)}')
                # Handle server_default for Boolean
                if col_name == "cross_learning_enabled":
                    op.execute("UPDATE bot_registry SET cross_learning_enabled = 1 WHERE cross_learning_enabled IS NULL")
            else:
                with op.batch_alter_table("bot_registry", schema=reg_schema) as batch_op:
                    batch_op.add_column(col_def)

    # knowledge_base kolone
    for col_name, col_def in [
        ("cross_bot_source", sa.Column("cross_bot_source", sa.Boolean(), nullable=False, server_default=sa.false())),
        ("source_template", sa.Column("source_template", sa.String(255), nullable=True)),
        ("source_bot_id", sa.Column("source_bot_id", sa.String(255), nullable=True)),
        ("template_version", sa.Column("template_version", sa.String(50), nullable=True)),
    ]:
        if not _column_exists(conn, "knowledge_base", col_name, kb_schema):
            if is_sqlite:
                op.execute(f'ALTER TABLE knowledge_base ADD COLUMN {col_name} {col_def.type.compile(conn.dialect)}')
                if col_name == "cross_bot_source":
                    op.execute("UPDATE knowledge_base SET cross_bot_source = 0 WHERE cross_bot_source IS NULL")
            else:
                with op.batch_alter_table("knowledge_base", schema=kb_schema) as batch_op:
                    batch_op.add_column(col_def)


def downgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    reg_schema = None if is_sqlite else "father"
    kb_schema = None if is_sqlite else "father"

    for table, schema, columns in [
        ("knowledge_base", kb_schema, ["template_version", "source_bot_id", "source_template", "cross_bot_source"]),
        ("bot_registry", reg_schema, ["industry_category", "cross_learning_enabled"]),
    ]:
        for col_name in columns:
            if _column_exists(conn, table, col_name, schema):
                if is_sqlite:
                    # SQLite doesn't support DROP COLUMN easily, skip
                    pass
                else:
                    with op.batch_alter_table(table, schema=schema) as batch_op:
                        batch_op.drop_column(col_name)
