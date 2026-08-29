"""add proactive_source to knowledge_base

Revision ID: 3c4d5e6f7a8b
Revises: 2b3c4d5e6f7a
Create Date: 2026-08-29 08:18:26.213329

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "3c4d5e6f7a8b"
down_revision: Union[str, Sequence[str], None] = "2b3c4d5e6f7a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"

    with op.batch_alter_table("knowledge_base", schema=None if is_sqlite else "child") as batch_op:
        batch_op.add_column(sa.Column("proactive_source", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    with op.batch_alter_table("knowledge_base", schema=None if is_sqlite else "child") as batch_op:
        batch_op.drop_column("proactive_source")
