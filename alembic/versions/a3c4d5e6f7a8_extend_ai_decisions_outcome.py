"""extend f_ai_decisions with outcome tracking columns

Revision ID: a3c4d5e6f7a8
Revises: c8d9e0f1a3b4
Create Date: 2026-08-28 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a3c4d5e6f7a8"
down_revision: Union[str, Sequence[str], None] = "c8d9e0f1a3b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.add_column(sa.Column("outcome_status", sa.String(20), server_default="pending"))
        batch_op.add_column(sa.Column("first_measured_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("last_measured_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("outcome_summary", sa.Text(), server_default="{}"))


def downgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.drop_column("outcome_summary")
        batch_op.drop_column("last_measured_at")
        batch_op.drop_column("first_measured_at")
        batch_op.drop_column("outcome_status")
