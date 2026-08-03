"""add import log promotion and service columns

Revision ID: a3f9c1d2e4b5
Revises: 0d5e4d8a209c
Create Date: 2026-08-03

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a3f9c1d2e4b5'
down_revision: Union[str, Sequence[str], None] = '0d5e4d8a209c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add promotion and service columns to import_logs table."""
    with op.batch_alter_table('import_logs', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('imported_promotions', sa.Integer(), nullable=False, server_default='0')
        )
        batch_op.add_column(
            sa.Column('imported_promotion_ids', sa.Text(), nullable=False, server_default='')
        )
        batch_op.add_column(
            sa.Column('imported_service_ids', sa.Text(), nullable=False, server_default='')
        )


def downgrade() -> None:
    """Remove promotion and service columns from import_logs table."""
    with op.batch_alter_table('import_logs', schema=None) as batch_op:
        batch_op.drop_column('imported_service_ids')
        batch_op.drop_column('imported_promotion_ids')
        batch_op.drop_column('imported_promotions')
