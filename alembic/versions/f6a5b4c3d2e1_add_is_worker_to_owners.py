"""add is_worker to owners

Revision ID: f6a5b4c3d2e1
Revises: a3f9c1d2e4b5
Create Date: 2026-08-10 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = 'f6a5b4c3d2e1'
down_revision: Union[str, Sequence[str], None] = 'a3f9c1d2e4b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('owners') as batch_op:
        batch_op.add_column(
            sa.Column('is_worker', sa.Boolean(), nullable=False,
                      server_default=sa.text('0'))
        )


def downgrade() -> None:
    with op.batch_alter_table('owners') as batch_op:
        batch_op.drop_column('is_worker')
