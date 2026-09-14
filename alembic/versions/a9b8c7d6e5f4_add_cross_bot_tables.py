"""add cross bot tables

Revision ID: a9b8c7d6e5f4
Revises: 3c4d5e6f7a8b
Create Date: 2026-08-29 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a9b8c7d6e5f4"
down_revision: Union[str, Sequence[str], None] = "3c4d5e6f7a8b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    op.create_table(
        "f_cross_bot_patterns",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("normalized_question", sa.Text(), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, default=1),
        sa.Column("unique_bots", sa.Integer(), nullable=False, default=1),
        sa.Column("total_appointments", sa.BigInteger(), nullable=False, default=0),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "normalized_question", name="uq_cross_bot_pattern"),
        **schema_arg,
    )

    op.create_table(
        "f_missing_service_candidates",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("normalized_name", sa.String(255), nullable=False),
        sa.Column("service_name", sa.String(255), nullable=False),
        sa.Column("request_count", sa.Integer(), nullable=False, default=1),
        sa.Column("unique_bots", sa.Integer(), nullable=False, default=1),
        sa.Column("status", sa.String(20), nullable=False, default="candidate"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "normalized_name", name="uq_missing_service"),
        **schema_arg,
    )

    op.create_table(
        "f_cross_bot_kb_entries",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("question_hash", sa.String(64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("language", sa.String(10), nullable=False, default="sr"),
        sa.Column("source_bot_id", sa.String(255), nullable=False),
        sa.Column("template_version", sa.String(50), nullable=True),
        sa.Column("conflict_resolution", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("propagated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("template", "question_hash", name="uq_cross_bot_kb"),
        **schema_arg,
    )

    op.create_table(
        "f_cross_bot_conflicts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("template", sa.String(255), nullable=False),
        sa.Column("question_hash", sa.String(64), nullable=False),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("conflicting_answers", sa.Text(), nullable=False, default="{}"),
        sa.Column("resolution", sa.String(20), nullable=False, default="pending"),
        sa.Column("resolved_answer", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.String(50), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema = FATHER_SCHEMA if not is_sqlite else None
    op.drop_table("f_cross_bot_conflicts", schema=schema)
    op.drop_table("f_cross_bot_kb_entries", schema=schema)
    op.drop_table("f_missing_service_candidates", schema=schema)
    op.drop_table("f_cross_bot_patterns", schema=schema)
