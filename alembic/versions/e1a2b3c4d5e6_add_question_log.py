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


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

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
        op.create_index("ix_f_question_log_bot_intent", "f_question_log", ["bot_id", "detected_intent"])
        op.create_index("ix_f_question_log_created", "f_question_log", ["created_at"])
    else:
        op.create_index(
            "ix_f_question_log_bot_intent",
            "f_question_log",
            ["bot_id", "detected_intent"],
            schema=FATHER_SCHEMA,
        )
        op.create_index(
            "ix_f_question_log_created",
            "f_question_log",
            ["created_at"],
            schema=FATHER_SCHEMA,
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.drop_index("ix_f_question_log_created", table_name="f_question_log")
        op.drop_index("ix_f_question_log_bot_intent", table_name="f_question_log")
    else:
        op.drop_index("ix_f_question_log_created", schema=FATHER_SCHEMA)
        op.drop_index("ix_f_question_log_bot_intent", schema=FATHER_SCHEMA)
    op.drop_table("f_question_log", schema=FATHER_SCHEMA if not is_sqlite else None)
