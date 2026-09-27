"""add canary tracking columns to f_model_registry

Revision ID: d2b3c4d5e6f7
Revises: c1a2b3d4e5f6
Create Date: 2026-09-26 22:20:00.000000

SI-6/7-v1-4 §7.4: canary traffic is 5% of optimizer-managed traffic, requires at
least 100 successful calls, and expires after 24 hours. The counters are persisted
so a canary survives a process restart and remains auditable (§3.4).
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "c1a2b3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add durable canary counters to f_model_registry."""
    op.add_column(
        "f_model_registry",
        sa.Column("canary_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "f_model_registry",
        sa.Column("canary_successful_calls", sa.Integer(), nullable=True),
    )
    op.add_column(
        "f_model_registry",
        sa.Column("canary_error_count", sa.Integer(), nullable=True),
    )
    op.add_column(
        "f_model_registry",
        sa.Column("canary_p99_ms", sa.Integer(), nullable=True),
    )
    op.add_column(
        "f_model_registry",
        sa.Column("canary_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_f_model_registry_canary_successful_calls",
        "f_model_registry",
        "canary_successful_calls IS NULL OR canary_successful_calls >= 0",
    )
    op.create_check_constraint(
        "ck_f_model_registry_canary_error_count",
        "f_model_registry",
        "canary_error_count IS NULL OR canary_error_count >= 0",
    )


def downgrade() -> None:
    """Drop the canary counters and their constraints."""
    op.drop_constraint(
        "ck_f_model_registry_canary_error_count", "f_model_registry", type_="check"
    )
    op.drop_constraint(
        "ck_f_model_registry_canary_successful_calls", "f_model_registry", type_="check"
    )
    op.drop_column("f_model_registry", "canary_expires_at")
    op.drop_column("f_model_registry", "canary_p99_ms")
    op.drop_column("f_model_registry", "canary_error_count")
    op.drop_column("f_model_registry", "canary_successful_calls")
    op.drop_column("f_model_registry", "canary_started_at")
