"""add proactive kb quality columns

Revision ID: d1e2f3a4b5c6
Revises: f1a2b3c4d5e6
Create Date: 2026-08-31

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_NAME = "fk_knowledge_base_source_question_id"


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def _column_exists(conn, table: str, column: str, schema: str | None = None) -> bool:
    inspector = sa.inspect(conn)
    cols = {c["name"] for c in inspector.get_columns(table, schema=schema)}
    return column in cols


def _index_exists(conn, table: str, index_name: str, schema: str | None = None) -> bool:
    """Check if index exists (works for SQLite and PostgreSQL)."""
    inspector = sa.inspect(conn)
    if schema:
        indexes = inspector.get_indexes(table, schema=schema)
    else:
        indexes = inspector.get_indexes(table)
    return any(idx["name"] == index_name for idx in indexes)


def upgrade() -> None:
    conn = op.get_bind()
    fs = None if _is_sqlite() else "father"
    
    with op.batch_alter_table("f_proactive_kb_queue", schema=fs) as batch_op:
        if not _column_exists(conn, "f_proactive_kb_queue", "template", fs):
            batch_op.add_column(sa.Column("template", sa.String(length=255), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "confidence", fs):
            batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "generated_answer", fs):
            batch_op.add_column(sa.Column("generated_answer", sa.Text(), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "reviewed_by", fs):
            batch_op.add_column(sa.Column("reviewed_by", sa.String(length=50), nullable=True))
        if not _column_exists(conn, "f_proactive_kb_queue", "reviewed_at", fs):
            batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        if not _index_exists(conn, "f_proactive_kb_queue", "ix_f_proactive_kb_queue_template", fs):
            batch_op.create_index("ix_f_proactive_kb_queue_template", ["template"])
    
    with op.batch_alter_table("bot_registry", schema=fs) as batch_op:
        if not _column_exists(conn, "bot_registry", "language_preference", fs):
            batch_op.add_column(sa.Column("language_preference", sa.String(length=10), nullable=True))
    
    with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
        if not _column_exists(conn, "knowledge_base", "template", None):
            batch_op.add_column(sa.Column("template", sa.String(length=255), nullable=True))
        if not _column_exists(conn, "knowledge_base", "confidence", None):
            batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        if not _column_exists(conn, "knowledge_base", "last_verified_at", None):
            batch_op.add_column(sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True))
        if not _column_exists(conn, "knowledge_base", "valid_until", None):
            batch_op.add_column(sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True))
        if not _column_exists(conn, "knowledge_base", "source_question_id", None):
            batch_op.add_column(sa.Column("source_question_id", sa.Integer(), nullable=True))
        # Note: template column has index=True in model, so index is auto-created
        # Don't create duplicate index
    
    # Add foreign key after both tables exist
    if not _is_sqlite():
        with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
            try:
                batch_op.create_foreign_key(
                    FK_NAME,
                    "f_proactive_kb_queue",
                    ["source_question_id"],
                    ["id"],
                    referent_schema=fs,
                )
            except Exception:
                pass


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    if not _is_sqlite():
        with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
            batch_op.drop_constraint(FK_NAME, type_="foreignkey")
    with op.batch_alter_table("f_proactive_kb_queue", schema=fs) as batch_op:
        batch_op.drop_index("ix_f_proactive_kb_queue_template")
        batch_op.drop_column("template")
        batch_op.drop_column("confidence")
        batch_op.drop_column("generated_answer")
        batch_op.drop_column("reviewed_by")
        batch_op.drop_column("reviewed_at")
    with op.batch_alter_table("bot_registry", schema=fs) as batch_op:
        batch_op.drop_column("language_preference")
    with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
        batch_op.drop_index("ix_knowledge_base_template")
        batch_op.drop_column("template")
        batch_op.drop_column("confidence")
        batch_op.drop_column("last_verified_at")
        batch_op.drop_column("valid_until")
        batch_op.drop_column("source_question_id")
