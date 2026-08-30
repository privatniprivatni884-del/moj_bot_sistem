"""add abtest tables

Revision ID: b1c2d3e4f5a6
Revises: b0a1c2d3e4f5
Create Date: 2026-08-30 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "b1c2d3e4f5a6"
down_revision: Union[str, Sequence[str], None] = "b0a1c2d3e4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    # f_experiments
    op.create_table(
        "f_experiments",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), default=""),
        sa.Column("status", sa.String(20), nullable=False, default="draft"),
        sa.Column("variant_type", sa.String(20), nullable=False),
        sa.Column("traffic_allocation", postgresql.JSONB(astext_type=sa.Text()), nullable=False, default={}),
        sa.Column("holdout_percentage", sa.Float(), nullable=False, default=0.05),
        sa.Column("ramp_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("guardrail_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("sequential_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("winner_variant_id", sa.BigInteger(), nullable=True),
        sa.Column("concluded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )

    # f_experiment_variants
    op.create_table(
        "f_experiment_variants",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False, default={}),
        sa.Column("weight", sa.Float(), nullable=False, default=1.0),
        sa.Column("is_control", sa.Boolean(), nullable=False, default=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.UniqueConstraint("experiment_id", "name", name="uq_exp_variant_name"),
        **schema_arg,
    )

    # f_experiment_assignments
    op.create_table(
        "f_experiment_assignments",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("assignment_type", sa.String(20), nullable=False),
        sa.Column("assignment_key", sa.String(255), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.ForeignKeyConstraint(["variant_id"], [f"{FATHER_SCHEMA}.f_experiment_variants.id"]),
        sa.UniqueConstraint("experiment_id", "assignment_type", "assignment_key", name="uq_exp_assignment"),
        **schema_arg,
    )

    # f_experiment_events
    op.create_table(
        "f_experiment_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(50), nullable=False),
        sa.Column("assignment_key", sa.String(255), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.ForeignKeyConstraint(["variant_id"], [f"{FATHER_SCHEMA}.f_experiment_variants.id"]),
        **schema_arg,
    )

    # f_experiment_results
    op.create_table(
        "f_experiment_results",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False, default=0),
        sa.Column("question_reduction_rate", sa.Float(), nullable=True),
        sa.Column("p_value", sa.Float(), nullable=True),
        sa.Column("outcome_status", sa.String(20), nullable=True),
        sa.Column("cost_per_interaction", sa.Float(), nullable=True),
        sa.Column("tokens_per_interaction", sa.Float(), nullable=True),
        sa.Column("success_rate", sa.Float(), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{FATHER_SCHEMA}.f_experiments.id"]),
        sa.ForeignKeyConstraint(["variant_id"], [f"{FATHER_SCHEMA}.f_experiment_variants.id"]),
        sa.UniqueConstraint("experiment_id", "variant_id", "window_days", name="uq_exp_result"),
        **schema_arg,
    )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema = FATHER_SCHEMA if not is_sqlite else None
    op.drop_table("f_experiment_results", schema=schema)
    op.drop_table("f_experiment_events", schema=schema)
    op.drop_table("f_experiment_assignments", schema=schema)
    op.drop_table("f_experiment_variants", schema=schema)
    op.drop_table("f_experiments", schema=schema)
