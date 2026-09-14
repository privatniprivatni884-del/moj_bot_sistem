"""extend cross template bridge with capacity and guardrail columns

Revision ID: 009_extend_cross_template_bridge
Revises: 008_extend_experiment_cross_template
Create Date: 2026-09-05

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "009_extend_cross_template_bridge"
down_revision: Union[str, Sequence[str], None] = "008_extend_experiment_cross_template"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB_VARIANT = postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_cross_template_bridge", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("max_concurrent_experiments", sa.Integer(), nullable=False, server_default="3"))
        batch_op.add_column(sa.Column("max_rps", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("current_experiments", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("current_rps", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("last_rps_reset", sa.DateTime(timezone=True), server_default=sa.func.now()))
        batch_op.add_column(sa.Column("guardrail_cost_multiplier", sa.Float(), nullable=False, server_default="2.0"))
        batch_op.add_column(sa.Column("guardrail_outcome_p_threshold", sa.Float(), nullable=False, server_default="0.1"))
        batch_op.add_column(sa.Column("guardrail_enabled", sa.Boolean(), nullable=False, server_default="true"))
        batch_op.add_column(sa.Column("guardrail_paused_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("guardrail_pause_reason", sa.String(200), nullable=True))
        batch_op.add_column(sa.Column("guardrail_pause_metadata", JSONB_VARIANT, nullable=True))
        batch_op.add_column(sa.Column("ab_experiments_running", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("last_propagated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_cross_template_bridge", schema=fs) as batch_op:
        batch_op.drop_column("last_propagated_at")
        batch_op.drop_column("ab_experiments_running")
        batch_op.drop_column("guardrail_pause_metadata")
        batch_op.drop_column("guardrail_pause_reason")
        batch_op.drop_column("guardrail_paused_at")
        batch_op.drop_column("guardrail_enabled")
        batch_op.drop_column("guardrail_outcome_p_threshold")
        batch_op.drop_column("guardrail_cost_multiplier")
        batch_op.drop_column("last_rps_reset")
        batch_op.drop_column("current_rps")
        batch_op.drop_column("current_experiments")
        batch_op.drop_column("max_rps")
        batch_op.drop_column("max_concurrent_experiments")
