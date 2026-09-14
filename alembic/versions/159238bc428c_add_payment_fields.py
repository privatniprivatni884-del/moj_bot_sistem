"""add payment fields

Revision ID: 159238bc428c
Revises: 14b931c19143
Create Date: 2026-07-27 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = '159238bc428c'
down_revision: Union[str, Sequence[str], None] = '012_add_core_child_tables'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'owners',
        sa.Column('accepts_online_payment', sa.Boolean(), nullable=False,
                  server_default=sa.false())
    )
    op.add_column(
        'services',
        sa.Column('currency', sa.String(length=10), nullable=False,
                  server_default=sa.text("'EUR'"))
    )
    op.add_column(
        'appointments',
        sa.Column('payment_status', sa.String(length=20), nullable=True)
    )


def downgrade() -> None:
    op.drop_column('appointments', 'payment_status')
    op.drop_column('services', 'currency')
    op.drop_column('owners', 'accepts_online_payment')
