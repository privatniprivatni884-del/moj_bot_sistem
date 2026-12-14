"""add question counter table for proactive KB

Revision ID: 1a2b3c4d5e6f
Revises: f2b3c4d5e6f7
Create Date: 2026-08-29 08:17:24.950800

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.exc import ProgrammingError, OperationalError

from alembic import op

revision: str = "1a2b3c4d5e6f"
down_revision: Union[str, Sequence[str], None] = "f2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _table_exists(conn, table: str) -> bool:
    """True if the table already exists (father schema on PG, plain on sqlite)."""
    is_sqlite = conn.dialect.name == "sqlite"
    insp = sa.inspect(conn)
    try:
        if is_sqlite:
            return table in insp.get_table_names()
        tables = insp.get_table_names(schema=FATHER_SCHEMA)
        return table in tables
    except Exception:
        return False


def _index_exists(conn, table: str, index_name: str, schema: str | None = None) -> bool:
    """Check if an index exists on the table."""
    is_sqlite = conn.dialect.name == "sqlite"
    insp = sa.inspect(conn)
    try:
        if is_sqlite:
            indexes = insp.get_indexes(table)
        else:
            indexes = insp.get_indexes(table, schema=schema)
        return any(idx["name"] == index_name for idx in indexes)
    except Exception:
        return False


def _constraint_exists(conn, table: str, constraint_name: str, schema: str | None = None) -> bool:
    """Check if a constraint exists on the table."""
    is_sqlite = conn.dialect.name == "sqlite"
    insp = sa.inspect(conn)
    try:
        if is_sqlite:
            return False  # SQLite constraints not checked via inspector
        constraint_names = insp.get_unique_constraints(table, schema=schema)
        return any(c["name"] == constraint_name for c in constraint_names)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    table_exists = _table_exists(conn, "f_question_counter")

    if not table_exists:
        # Create table WITHOUT unique constraint first
        op.create_table(
            "f_question_counter",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("bot_id", sa.String(255), nullable=False),
            sa.Column("language", sa.String(10), nullable=False),
            sa.Column("intent", sa.String(50), nullable=False),
            sa.Column("normalized_question", sa.Text(), nullable=False),
            sa.Column("count", sa.Integer(), nullable=False, default=0),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            **schema_arg,
        )
        if not is_sqlite:
            op.create_index("ix_question_counter_bot", "f_question_counter", ["bot_id"], schema=FATHER_SCHEMA)

    # Add unique constraint if it doesn't exist - use robust check
    if not is_sqlite:
        # Check if constraint exists using inspector
        constraint_exists = _constraint_exists(conn, "f_question_counter", "uq_question_counter", schema=FATHER_SCHEMA)

        if not constraint_exists:
            # Add the unique constraint
            conn.execute(sa.text(f"""
                ALTER TABLE {FATHER_SCHEMA}.f_question_counter
                ADD CONSTRAINT uq_question_counter UNIQUE (bot_id, language, intent, normalized_question)
            """))
    else:
        # SQLite: use raw SQL
        try:
            conn.execute(sa.text(
                'CREATE UNIQUE INDEX uq_question_counter ON f_question_counter (bot_id, language, intent, normalized_question)'
            ))
        except Exception as e:
            if "already exists" not in str(e).lower() and "duplicate" not in str(e).lower():
                raise

    # Create index if it doesn't exist
    if not is_sqlite:
        if not _index_exists(conn, "f_question_counter", "ix_question_counter_bot", schema=FATHER_SCHEMA):
            op.create_index("ix_question_counter_bot", "f_question_counter", ["bot_id"], schema=FATHER_SCHEMA)


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        op.drop_index("ix_question_counter_bot", schema=FATHER_SCHEMA)
    op.drop_table("f_question_counter", schema=FATHER_SCHEMA if not is_sqlite else None)