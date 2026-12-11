"""add si3 v2 quality columns to proactive_kb_queue, knowledge_base, bot_registry

Revision ID: 20260922_120000
Revises: 9200748ae5b0
Create Date: 2026-09-22 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "20260922_120000"
down_revision: Union[str, Sequence[str], None] = "9200748ae5b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def _schema() -> str | None:
    return None if _is_sqlite() else FATHER_SCHEMA


def _column_exists(conn, table: str, column: str, schema: str | None = None) -> bool:
    inspector = sa.inspect(conn)
    cols = {c["name"] for c in inspector.get_columns(table, schema=schema)}
    return column in cols


def upgrade() -> None:
    """Add quality columns to existing tables."""
    conn = op.get_bind()
    schema = _schema()
    is_sqlite = conn.dialect.name == "sqlite"

    # f_proactive_kb_queue - add quality and review columns
    with op.batch_alter_table("f_proactive_kb_queue", schema=schema) as batch_op:
        if not _column_exists(conn, "f_proactive_kb_queue", "quality_gate_result", schema):
            batch_op.add_column(sa.Column("quality_gate_result", sa.String(20), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "quality_gate_score", schema):
            batch_op.add_column(sa.Column("quality_gate_score", sa.Float(), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "confidence_dims", schema):
            batch_op.add_column(sa.Column("confidence_dims", postgresql.JSONB().with_variant(sa.JSON(), "sqlite"), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "calibrated_confidence", schema):
            batch_op.add_column(sa.Column("calibrated_confidence", sa.Float(), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "review_assignee_id", schema):
            batch_op.add_column(sa.Column("review_assignee_id", sa.Integer(), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "review_sla_due", schema):
            batch_op.add_column(sa.Column("review_sla_due", sa.DateTime(timezone=True), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "review_started_at", schema):
            batch_op.add_column(sa.Column("review_started_at", sa.DateTime(timezone=True), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "review_completed_at", schema):
            batch_op.add_column(sa.Column("review_completed_at", sa.DateTime(timezone=True), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "review_decision", schema):
            batch_op.add_column(sa.Column("review_decision", sa.String(20), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "review_diff", schema):
            batch_op.add_column(sa.Column("review_diff", postgresql.JSONB().with_variant(sa.JSON(), "sqlite"), nullable=True))
        try:
            batch_op.create_index("ix_f_proactive_kb_queue_quality_gate", ["quality_gate_result"])
        except Exception:
            pass
        try:
            batch_op.create_index("ix_f_proactive_kb_queue_review_assignee", ["review_assignee_id"])
        except Exception:
            pass
        try:
            batch_op.create_index("ix_f_proactive_kb_queue_review_sla", ["review_sla_due"])
        except Exception:
            pass

    # knowledge_base - add quality columns
    with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
        if not _column_exists(conn, "knowledge_base", "quality_gate_result", None):
            batch_op.add_column(sa.Column("quality_gate_result", sa.String(20), nullable=True))
        if not _column_exists(conn, "knowledge_base", "quality_gate_score", None):
            batch_op.add_column(sa.Column("quality_gate_score", sa.Float(), nullable=True))
        if not _column_exists(conn, "knowledge_base", "calibrated_confidence", None):
            batch_op.add_column(sa.Column("calibrated_confidence", sa.Float(), nullable=True))
        try:
            batch_op.create_index("ix_knowledge_base_quality_gate", ["quality_gate_result"])
        except Exception:
            pass

    # bot_registry - add reviewer_config column
    with op.batch_alter_table("bot_registry", schema=schema) as batch_op:
        if not _column_exists(conn, "bot_registry", "reviewer_config", schema):
            batch_op.add_column(sa.Column("reviewer_config", postgresql.JSONB().with_variant(sa.JSON(), "sqlite"), nullable=True))


def downgrade() -> None:
    """Remove quality columns from existing tables."""
    schema = _schema()

    with op.batch_alter_table("f_proactive_kb_queue", schema=schema) as batch_op:
        batch_op.drop_index("ix_f_proactive_kb_queue_review_sla")
        batch_op.drop_index("ix_f_proactive_kb_queue_review_assignee")
        batch_op.drop_index("ix_f_proactive_kb_queue_quality_gate")
        batch_op.drop_column("review_diff")
        batch_op.drop_column("review_decision")
        batch_op.drop_column("review_completed_at")
        batch_op.drop_column("review_started_at")
        batch_op.drop_column("review_sla_due")
        batch_op.drop_column("review_assignee_id")
        batch_op.drop_column("calibrated_confidence")
        batch_op.drop_column("confidence_dims")
        batch_op.drop_column("quality_gate_score")
        batch_op.drop_column("quality_gate_result")

    with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
        batch_op.drop_index("ix_knowledge_base_quality_gate")
        batch_op.drop_column("calibrated_confidence")
        batch_op.drop_column("quality_gate_score")
        batch_op.drop_column("quality_gate_result")

    with op.batch_alter_table("bot_registry", schema=schema) as batch_op:
        batch_op.drop_column("reviewer_config")
