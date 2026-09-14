"""extend experiments with cross-template columns

Revision ID: 008_extend_experiment_cross_template
Revises: 007_extend_cross_bot_experiment
Create Date: 2026-09-05

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "008_extend_experiment_cross_template"
down_revision: Union[str, Sequence[str], None] = "007_extend_cross_bot_experiment"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB_VARIANT = postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("cross_template_enabled", sa.Boolean(), nullable=False, server_default="false"))
        batch_op.add_column(sa.Column("source_template", sa.String(255), nullable=True))
        batch_op.add_column(sa.Column("target_templates", JSONB_VARIANT, nullable=True))
        batch_op.add_column(sa.Column("bridge_strategy", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("propagation_mode", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("pause_reason", sa.String(255), nullable=True))


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.drop_column("pause_reason")
        batch_op.drop_column("propagation_mode")
        batch_op.drop_column("bridge_strategy")
        batch_op.drop_column("target_templates")
        batch_op.drop_column("source_template")
        batch_op.drop_column("cross_template_enabled")
