"""add cross bot registry and knowledge base columns

Revision ID: b0a1c2d3e4f5
Revises: a9b8c7d6e5f4
Create Date: 2026-08-29 10:05:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b0a1c2d3e4f5"
down_revision: Union[str, Sequence[str], None] = "a9b8c7d6e5f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    reg_schema = None if is_sqlite else "father"
    kb_schema = None if is_sqlite else "child"

    with op.batch_alter_table("bot_registry", schema=reg_schema) as batch_op:
        batch_op.add_column(sa.Column("cross_learning_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column("industry_category", sa.String(100), nullable=True))

    with op.batch_alter_table("knowledge_base", schema=kb_schema) as batch_op:
        batch_op.add_column(sa.Column("cross_bot_source", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("source_template", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("source_bot_id", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("template_version", sa.String(50), nullable=True))


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    reg_schema = None if is_sqlite else "father"
    kb_schema = None if is_sqlite else "child"
    with op.batch_alter_table("knowledge_base", schema=kb_schema) as batch_op:
        batch_op.drop_column("template_version")
        batch_op.drop_column("source_bot_id")
        batch_op.drop_column("source_template")
        batch_op.drop_column("cross_bot_source")
    with op.batch_alter_table("bot_registry", schema=reg_schema) as batch_op:
        batch_op.drop_column("industry_category")
        batch_op.drop_column("cross_learning_enabled")