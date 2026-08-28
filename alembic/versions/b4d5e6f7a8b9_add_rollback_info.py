"""add rollback_info to f_ai_decisions

Revision ID: b4d5e6f7a8b9
Revises: a3c4d5e6f7a8
Create Date: 2026-08-28 10:01:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b4d5e6f7a8b9"
down_revision: Union[str, Sequence[str], None] = "a3c4d5e6f7a8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.add_column(sa.Column("rollback_info", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.drop_column("rollback_info")
