"""add si3 v2 review tables: kb_review_audit, kb_quality_gate_log, kb_review_config

Revision ID: 20260922_120001
Revises: 20260922_120000
Create Date: 2026-09-22 12:00:01.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20260922_120001"
down_revision: Union[str, Sequence[str], None] = "20260922_120000"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def _schema() -> str | None:
    return None if _is_sqlite() else FATHER_SCHEMA


def upgrade() -> None:
    """Create review and quality gate tables."""
    is_sqlite = _is_sqlite()
    schema = _schema()
    _json_type = sa.JSON if is_sqlite else postgresql.JSONB

    # kb_review_audit - audit trail for KB review actions
    op.create_table(
        "kb_review_audit",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("queue_entry_id", sa.BigInteger(), nullable=False, index=True),
        sa.Column("reviewer_id", sa.Integer(), nullable=True, index=True),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("old_values", _json_type, nullable=True),
        sa.Column("new_values", _json_type, nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )

    if not is_sqlite:
        op.create_index("ix_kb_review_audit_queue_entry", "kb_review_audit", ["queue_entry_id"], schema=FATHER_SCHEMA)
        op.create_index("ix_kb_review_audit_reviewer", "kb_review_audit", ["reviewer_id"], schema=FATHER_SCHEMA)
        op.create_index("ix_kb_review_audit_created", "kb_review_audit", ["created_at"], schema=FATHER_SCHEMA)

    # kb_quality_gate_log - log of quality gate evaluations
    op.create_table(
        "kb_quality_gate_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("queue_entry_id", sa.BigInteger(), nullable=False, index=True),
        sa.Column("gate_name", sa.String(100), nullable=False),
        sa.Column("gate_version", sa.String(20), nullable=True),
        sa.Column("input_data", _json_type, nullable=True),
        sa.Column("result", sa.String(20), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("threshold", sa.Float(), nullable=True),
        sa.Column("details", _json_type, nullable=True),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )

    if not is_sqlite:
        op.create_index("ix_kb_quality_gate_log_queue_entry", "kb_quality_gate_log", ["queue_entry_id"], schema=FATHER_SCHEMA)
        op.create_index("ix_kb_quality_gate_log_gate", "kb_quality_gate_log", ["gate_name"], schema=FATHER_SCHEMA)
        op.create_index("ix_kb_quality_gate_log_evaluated", "kb_quality_gate_log", ["evaluated_at"], schema=FATHER_SCHEMA)

    # kb_review_config - per-bot review configuration (distinct from ProactiveKBConfig)
    op.create_table(
        "kb_review_config",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=False, unique=True, index=True),
        sa.Column("reviewer_ids", _json_type, nullable=False, server_default="[]"),
        sa.Column("sla_hours", sa.Integer(), nullable=False, server_default="24"),
        sa.Column("auto_assign", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("quality_gates", _json_type, nullable=False, server_default="[]"),
        sa.Column("min_confidence_threshold", sa.Float(), nullable=False, server_default="0.7"),
        sa.Column("require_review_above_confidence", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )

    if not is_sqlite:
        op.create_index("ix_kb_review_config_bot", "kb_review_config", ["bot_id"], schema=FATHER_SCHEMA)


def downgrade() -> None:
    """Drop review and quality gate tables."""
    is_sqlite = _is_sqlite()
    schema = _schema()

    if not is_sqlite:
        op.drop_index("ix_kb_review_config_bot", "kb_review_config", schema=FATHER_SCHEMA)
    op.drop_table("kb_review_config", schema=schema)

    if not is_sqlite:
        op.drop_index("ix_kb_quality_gate_log_evaluated", "kb_quality_gate_log", schema=FATHER_SCHEMA)
        op.drop_index("ix_kb_quality_gate_log_gate", "kb_quality_gate_log", schema=FATHER_SCHEMA)
        op.drop_index("ix_kb_quality_gate_log_queue_entry", "kb_quality_gate_log", schema=FATHER_SCHEMA)
    op.drop_table("kb_quality_gate_log", schema=schema)

    if not is_sqlite:
        op.drop_index("ix_kb_review_audit_created", "kb_review_audit", schema=FATHER_SCHEMA)
        op.drop_index("ix_kb_review_audit_reviewer", "kb_review_audit", schema=FATHER_SCHEMA)
        op.drop_index("ix_kb_review_audit_queue_entry", "kb_review_audit", schema=FATHER_SCHEMA)
    op.drop_table("kb_review_audit", schema=schema)
