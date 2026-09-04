"""add proactive KB queue table

Revision ID: 2b3c4d5e6f7a
Revises: 1a2b3c4d5e6f
Create Date: 2026-08-29 08:17:49.141437

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "2b3c4d5e6f7a"
down_revision: Union[str, Sequence[str], None] = "1a2b3c4d5e6f"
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
    if not _table_exists(conn, "f_proactive_kb_queue"):
        op.create_table(
            "f_proactive_kb_queue",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("bot_id", sa.String(255), nullable=False, index=True),
            sa.Column("question_text", sa.Text(), nullable=False),
            sa.Column("normalized_question", sa.Text(), nullable=False),
            sa.Column("intent", sa.String(50), nullable=False),
            sa.Column("language", sa.String(10), nullable=False, default="sr"),
            sa.Column("occurrence_count", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, default="pending"),
            sa.Column("retry_count", sa.Integer(), nullable=False, default=0),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("bot_id", "normalized_question", "intent", "language", name="uq_proactive_kb_queue"),
            **schema_arg,
        )
        if not is_sqlite:
            op.create_index("ix_proactive_kb_queue_bot", "f_proactive_kb_queue", ["bot_id"], schema=FATHER_SCHEMA)
            op.create_index("ix_proactive_kb_queue_status", "f_proactive_kb_queue", ["status"], schema=FATHER_SCHEMA)


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        op.drop_index("ix_proactive_kb_queue_status", schema=FATHER_SCHEMA)
        op.drop_index("ix_proactive_kb_queue_bot", schema=FATHER_SCHEMA)
    op.drop_table("f_proactive_kb_queue", schema=FATHER_SCHEMA if not is_sqlite else None)
