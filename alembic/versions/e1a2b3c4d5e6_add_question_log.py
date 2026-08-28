"""add f_question_log table for question text tracking

Revision ID: e1a2b3c4d5e6
Revises: b4d5e6f7a8b9
Create Date: 2026-08-28 10:02:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "b4d5e6f7a8b9"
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

    # Idempotentno: tabelu moze vec da je kreirao prethodni alignment
    # migration (c7d8e9f0a1b2) iz model metadata — preskoci ako postoji.
    if not _table_exists(conn, "f_question_log"):
        op.create_table(
            "f_question_log",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("bot_id", sa.String(255), nullable=False),
            sa.Column("event_key", sa.String(64), nullable=True),
            sa.Column("question_text", sa.Text(), nullable=False),
            sa.Column("detected_intent", sa.String(50), nullable=True),
            sa.Column("language", sa.String(10), server_default="sr", nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.PrimaryKeyConstraint("id"),
            **schema_arg,
        )

    if is_sqlite:
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_f_question_log_bot_intent "
            "ON f_question_log (bot_id, detected_intent)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_f_question_log_created "
            "ON f_question_log (created_at)"
        )
    else:
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_f_question_log_bot_intent "
            f"ON {FATHER_SCHEMA}.f_question_log (bot_id, detected_intent)"
        )
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_f_question_log_created "
            f"ON {FATHER_SCHEMA}.f_question_log (created_at)"
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.execute("DROP INDEX IF EXISTS ix_f_question_log_created")
        op.execute("DROP INDEX IF EXISTS ix_f_question_log_bot_intent")
    else:
        op.execute(f"DROP INDEX IF EXISTS {FATHER_SCHEMA}.ix_f_question_log_created")
        op.execute(f"DROP INDEX IF EXISTS {FATHER_SCHEMA}.ix_f_question_log_bot_intent")
    op.execute(
        "DROP TABLE IF EXISTS f_question_log"
        if is_sqlite
        else f"DROP TABLE IF EXISTS {FATHER_SCHEMA}.f_question_log"
    )
