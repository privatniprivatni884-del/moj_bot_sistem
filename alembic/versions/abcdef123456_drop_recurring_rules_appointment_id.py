"""drop recurring_rules.appointment_id (uklanja ciklus FK)

Revision ID: abcdef123456
Revises: f6a5b4c3d2e1
Create Date: 2026-08-13 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "abcdef123456"
down_revision: Union[str, Sequence[str], None] = "f6a5b4c3d2e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE recurring_rules"
        " DROP CONSTRAINT IF EXISTS recurring_rules_appointment_id_fkey"
    )
    op.execute("ALTER TABLE recurring_rules DROP COLUMN IF EXISTS appointment_id")


def downgrade() -> None:
    op.add_column(
        "recurring_rules",
        sa.Column("appointment_id", sa.Integer(), nullable=False),
    )
    op.create_foreign_key(
        "recurring_rules_appointment_id_fkey",
        "recurring_rules",
        "appointments",
        ["appointment_id"],
        ["id"],
    )
