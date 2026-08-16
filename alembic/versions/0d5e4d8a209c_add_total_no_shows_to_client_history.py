"""add_total_no_shows_to_client_history

Revision ID: 0d5e4d8a209c
Revises: b2c3d4e5f6a7
Create Date: 2026-08-02 10:34:56.606548

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0d5e4d8a209c'
down_revision: Union[str, Sequence[str], None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add total_no_shows column to client_history table."""
    with op.batch_alter_table('client_history', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('total_no_shows', sa.Integer(), nullable=False, server_default='0')
        )


def downgrade() -> None:
    """Remove total_no_shows column from client_history table."""
    with op.batch_alter_table('client_history', schema=None) as batch_op:
        batch_op.drop_column('total_no_shows')
