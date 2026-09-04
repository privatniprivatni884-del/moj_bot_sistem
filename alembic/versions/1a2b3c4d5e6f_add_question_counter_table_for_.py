"""add question counter table for proactive KB

Revision ID: 1a2b3c4d5e6f
Revises: f2b3c4d5e6f7
Create Date: 2026-08-29 08:17:24.950800

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "1a2b3c4d5e6f"
down_revision: Union[str, Sequence[str], None] = "f2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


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
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    # Idempotentno: tabelu moze vec da je kreirao alignment migration (c7d8e9f0a1b2)
    # iz model metadata — preskoci ako postoji.
    if not _table_exists(conn, "f_question_counter"):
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
            sa.UniqueConstraint("bot_id", "language", "intent", "normalized_question", name="uq_question_counter"),
            **schema_arg,
        )
        if not is_sqlite:
            op.create_index("ix_question_counter_bot", "f_question_counter", ["bot_id"], schema=FATHER_SCHEMA)


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        op.drop_index("ix_question_counter_bot", schema=FATHER_SCHEMA)
    op.drop_table("f_question_counter", schema=FATHER_SCHEMA if not is_sqlite else None)
