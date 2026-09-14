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
    with op.batch_alter_table('owners') as batch_op:
        batch_op.add_column(
            sa.Column('accepts_online_payment', sa.Boolean(), nullable=False,
                      server_default=sa.false())
        )

    with op.batch_alter_table('services') as batch_op:
        batch_op.add_column(
            sa.Column('currency', sa.String(length=10), nullable=False,
                      server_default=sa.text("'EUR'"))
        )

    with op.batch_alter_table('appointments') as batch_op:
        batch_op.add_column(
            sa.Column('payment_status', sa.String(length=20), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table('appointments') as batch_op:
        batch_op.drop_column('payment_status')
    with op.batch_alter_table('services') as batch_op:
        batch_op.drop_column('currency')
    with op.batch_alter_table('owners') as batch_op:
        batch_op.drop_column('accepts_online_payment')
