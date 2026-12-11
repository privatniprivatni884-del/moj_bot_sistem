"""drop recurring_rules.appointment_id (uklanja ciklus FK)

Revision ID: abcdef123456
Revises: f6a5b4c3d2e1
Create Date: 2026-08-13 12:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "abcdef123456"
down_revision: Union[str, Sequence[str], None] = "f6a5b4c3d2e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE recurring_rules DROP COLUMN IF EXISTS appointment_id")
        return
    
    # For SQLite, check if column exists before dropping
    inspector = sa.inspect(bind)
    columns = [col['name'] for col in inspector.get_columns('recurring_rules')]
    if 'appointment_id' in columns:
        with op.batch_alter_table("recurring_rules") as batch_op:
            batch_op.drop_column("appointment_id")


def downgrade() -> None:
    with op.batch_alter_table("recurring_rules") as batch_op:
        batch_op.add_column(sa.Column("appointment_id", sa.Integer(), nullable=False))
        batch_op.create_foreign_key(
            "recurring_rules_appointment_id_fkey",
            "appointments",
            ["appointment_id"],
            ["id"],
        )
