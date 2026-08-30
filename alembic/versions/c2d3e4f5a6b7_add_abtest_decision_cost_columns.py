"""add abtest decision and cost log columns

Revision ID: c2d3e4f5a6b7
Revises: b1c2d3e4f5a6
Create Date: 2026-08-30 10:05:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, Sequence[str], None] = "b1c2d3e4f5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    father_schema = None if is_sqlite else "father"

    with op.batch_alter_table("f_ai_decisions", schema=father_schema) as batch_op:
        batch_op.add_column(sa.Column("experiment_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("experiment_variant_id", sa.BigInteger(), nullable=True))

    with op.batch_alter_table("ai_cost_logs", schema=father_schema) as batch_op:
        batch_op.add_column(sa.Column("experiment_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("experiment_variant_id", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    father_schema = None if is_sqlite else "father"
    with op.batch_alter_table("ai_cost_logs", schema=father_schema) as batch_op:
        batch_op.drop_column("experiment_variant_id")
        batch_op.drop_column("experiment_id")
    with op.batch_alter_table("f_ai_decisions", schema=father_schema) as batch_op:
        batch_op.drop_column("experiment_variant_id")
        batch_op.drop_column("experiment_id")
