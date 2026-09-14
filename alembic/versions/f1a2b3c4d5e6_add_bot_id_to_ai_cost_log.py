"""add bot_id to ai_cost_log

Revision ID: f1a2b3c4d5e6
Revises: c2d3e4f5a6b7
Create Date: 2026-08-31

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    binding = op.get_bind()
    father_schema = None if _is_sqlite() else "father"
    with op.batch_alter_table("ai_cost_log", schema=father_schema) as batch_op:
        batch_op.add_column(sa.Column("bot_id", sa.String(length=255), nullable=True))
        batch_op.create_index("ix_ai_cost_log_bot_id", ["bot_id"])


def downgrade() -> None:
    binding = op.get_bind()
    father_schema = None if _is_sqlite() else "father"
    with op.batch_alter_table("ai_cost_log", schema=father_schema) as batch_op:
        batch_op.drop_index("ix_ai_cost_log_bot_id")
        batch_op.drop_column("bot_id")
