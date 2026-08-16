"""add recurring rules

Revision ID: 14b931c19143
Revises: 56d4ebcf69af
Create Date: 2026-07-27 07:30:00.268211

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = '14b931c19143'
down_revision: Union[str, Sequence[str], None] = '56d4ebcf69af'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('recurring_rules',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('appointment_id', sa.Integer(), nullable=False),
        sa.Column('frequency', sa.String(length=20), nullable=False),
        sa.Column('day_of_week', sa.Integer(), nullable=False),
        sa.Column('end_date', sa.Date(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True),
                  server_default=sa.text('(CURRENT_TIMESTAMP)'), nullable=False),
        sa.ForeignKeyConstraint(['appointment_id'], ['appointments.id'], ),
        sa.PrimaryKeyConstraint('id')
    )

    with op.batch_alter_table('appointments') as batch_op:
        batch_op.add_column(
            sa.Column('recurring_rule_id', sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            'fk_appointments_recurring_rule_id',
            'recurring_rules',
            ['recurring_rule_id'],
            ['id'],
        )


def downgrade() -> None:
    with op.batch_alter_table('appointments') as batch_op:
        batch_op.drop_constraint('fk_appointments_recurring_rule_id',
                                 type_='foreignkey')
        batch_op.drop_column('recurring_rule_id')

    op.drop_table('recurring_rules')
