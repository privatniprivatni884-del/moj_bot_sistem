"""add payment fields

Revision ID: 159238bc428c
Revises: 14b931c19143
Create Date: 2026-07-27 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

revision: str = '159238bc428c'
down_revision: Union[str, Sequence[str], None] = '012_add_core_child_tables'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(table_name: str, column_name: str) -> bool:
    """Check if a column exists in a table (idempotent migration helper)."""
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = [col['name'] for col in inspector.get_columns(table_name)]
    return column_name in columns


def upgrade() -> None:
    # accepts_online_payment on owners - new column, safe to add directly
    op.add_column(
        'owners',
        sa.Column('accepts_online_payment', sa.Boolean(), nullable=False,
                  server_default=sa.false())
    )

    # currency on services - may already exist from migration 012_add_core_child_tables
    if not _column_exists('services', 'currency'):
        op.add_column(
            'services',
            sa.Column('currency', sa.String(length=10), nullable=False,
                      server_default=sa.text("'EUR'"))
        )

    # payment_status on appointments - may already exist from migration 012 (with default=None)
    if not _column_exists('appointments', 'payment_status'):
        op.add_column(
            'appointments',
            sa.Column('payment_status', sa.String(length=20), nullable=True)
        )


def downgrade() -> None:
    # Idempotent drops - check existence first
    if _column_exists('appointments', 'payment_status'):
        op.drop_column('appointments', 'payment_status')
    if _column_exists('services', 'currency'):
        op.drop_column('services', 'currency')
    if _column_exists('owners', 'accepts_online_payment'):
        op.drop_column('owners', 'accepts_online_payment')
