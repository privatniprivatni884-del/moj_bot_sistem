"""add f_experiments and f_experiment_variants tables

Revision ID: add_experiment_tables
Revises: add_monthly_supervisor_reports
Create Date: 2026-11-24 00:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = 'add_experiment_tables'
down_revision: Union[str, Sequence[str], None] = 'add_monthly_supervisor_reports'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {}
    return {"schema": "father"}


def upgrade() -> None:
    schema_arg = _schema_arg()

    # f_experiments table
    op.create_table(
        "f_experiments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("template", sa.String(255), nullable=True),
        sa.Column("status", sa.String(50), default="draft"),
        sa.Column("variant_type", sa.String(50), default="ab"),
        sa.Column("traffic_allocation", sa.JSON(), nullable=True),
        sa.Column("holdout_percentage", sa.Float(), default=0.0),
        sa.Column("ramp_config", sa.JSON(), nullable=True),
        sa.Column("guardrail_config", sa.JSON(), nullable=True),
        sa.Column("sequential_config", sa.JSON(), nullable=True),
        sa.Column("power_config", sa.JSON(), nullable=True),
        sa.Column("winner_variant_id", sa.Integer(), nullable=True),
        sa.Column("concluded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bandit_enabled", sa.Boolean(), default=False),
        sa.Column("bandit_type", sa.String(50), nullable=True),
        sa.Column("bandit_config", sa.JSON(), nullable=True),
        sa.Column("bandit_reward_type", sa.String(50), nullable=True),
        sa.Column("cohort_enabled", sa.Boolean(), default=False),
        sa.Column("cohort_allocation", sa.JSON(), nullable=True),
        sa.Column("assignment_ttl_days", sa.Integer(), default=30),
        sa.Column("cohort_consistency", sa.String(20), default="session"),
        sa.Column("cross_template_enabled", sa.Boolean(), default=False),
        sa.Column("source_template", sa.String(255), nullable=True),
        sa.Column("target_templates", sa.JSON(), nullable=True),
        sa.Column("bridge_strategy", sa.String(50), default="auto"),
        sa.Column("propagation_mode", sa.String(50), default="canary"),
        sa.Column("traffic_allocation", sa.JSON(), nullable=True),
        sa.Column("holdout_percentage", sa.Float(), default=0.0),
        sa.Column("ramp_config", sa.JSON(), nullable=True),
        sa.Column("guardrail_config", sa.JSON(), nullable=True),
        sa.Column("sequential_config", sa.JSON(), nullable=True),
        sa.Column("power_config", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        **({"schema": "father"}),
    )
    op.create_index("ix_f_experiments_status", "f_experiments", ["status"], **({"schema": "father"}))
    op.create_index("ix_f_experiments_template", "f_experiments", ["template"], **({"schema": "father"}))

    # f_experiment_variants table
    op.create_table(
        "f_experiment_variants",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
        sa.Column("experiment_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("config", sa.JSON(), nullable=True),
        sa.Column("weight", sa.Float(), default=1.0),
        sa.Column("is_control", sa.Boolean(), default=False),
        sa.Column("bandit_reward_type", sa.String(50), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], ["father.f_experiments.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("experiment_id", "name", name="uq_f_experiment_variants_exp_name"),
        **({"schema": "father"}),
    )
    op.create_index("ix_f_experiment_variants_experiment_id", "f_experiment_variants", ["experiment_id"], **({"schema": "father"}))


def downgrade() -> None:
    schema_arg = {"schema": "father"}
    op.drop_index("ix_f_experiment_variants_experiment_id", table_name="f_experiment_variants", **({"schema": "father"}))
    op.drop_table("f_experiment_variants", **({"schema": "father"}))
    op.drop_index("ix_f_experiments_template", table_name="f_experiments", **({"schema": "father"}))
    op.drop_index("ix_f_experiments_status", table_name="f_experiments", **({"schema": "father"}))
    op.drop_table("f_experiments", **({"schema": "father"}))