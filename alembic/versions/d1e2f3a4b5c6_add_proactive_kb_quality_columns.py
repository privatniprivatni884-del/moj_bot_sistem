"""add proactive kb quality columns

Revision ID: d1e2f3a4b5c6
Revises: f1a2b3c4d5e6
Create Date: 2026-08-31

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_proactive_kb_queue", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("template", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("generated_answer", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_by", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_f_proactive_kb_queue_template", ["template"])
    with op.batch_alter_table("bot_registry", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("language_preference", sa.String(length=10), nullable=True))
    with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
        batch_op.add_column(sa.Column("template", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("source_question_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_knowledge_base_template", ["template"])
    # Add foreign key after both tables exist
    if not _is_sqlite():
        with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
            batch_op.create_foreign_key(
                "fk_knowledge_base_source_question_id",
                "f_proactive_kb_queue",
                ["source_question_id"],
                ["id"],
                referent_schema=fs,
            )


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    if not _is_sqlite():
        with op.batch_alter_table("knowledge_base", schema=None) as batch_op:
            batch_op.drop_constraint("fk_knowledge_base_source_question_id", type_="foreignkey")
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
