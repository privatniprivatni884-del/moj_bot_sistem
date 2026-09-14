"""extend cross bot experiment with link columns

Revision ID: 007_extend_cross_bot_experiment
Revises: 006_add_cross_bot_experiment_entry
Create Date: 2026-09-05

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "007_extend_cross_bot_experiment"
down_revision: Union[str, Sequence[str], None] = "006_add_cross_bot_experiment_entry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_cross_bot_experiment", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("source_experiment_id", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("bridge_id", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_cross_bot_experiment", schema=fs) as batch_op:
        batch_op.drop_column("bridge_id")
        batch_op.drop_column("source_experiment_id")
