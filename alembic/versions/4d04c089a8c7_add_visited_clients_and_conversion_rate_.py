"""add visited_clients and conversion_rate to monthly_reports

Revision ID: 4d04c089a8c7
Revises: 20260925_02
Create Date: 2026-09-24 22:28:11.816268

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '4d04c089a8c7'
down_revision: Union[str, Sequence[str], None] = '20260925_02'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "monthly_reports",
        sa.Column("visited_clients", sa.Integer(), nullable=False, server_default="0"),
        schema="father",
    )
    op.add_column(
        "monthly_reports",
        sa.Column("conversion_rate", sa.Float(), nullable=True),
        schema="father",
    )


def downgrade() -> None:
    op.drop_column("monthly_reports", "conversion_rate", schema="father")
    op.drop_column("monthly_reports", "visited_clients", schema="father")
