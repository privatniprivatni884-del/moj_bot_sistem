"""SI-5-v2: add bandit tables + Experiment/ExperimentVariant columns

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-09-02

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    """Return schema argument dict for non-SQLite dialects."""
    if _is_sqlite():
        return {}
    return {"schema": FATHER_SCHEMA}


def upgrade() -> None:
    schema_arg = _schema_arg()
    fs = None if _is_sqlite() else FATHER_SCHEMA

    # ============================================================
    # 1. f_bandit_state - posterior parameters per variant
    # ============================================================
    op.create_table(
        "f_bandit_state",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.Integer(), nullable=False),
        sa.Column("variant_id", sa.Integer(), nullable=False),
        sa.Column("alpha", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("beta", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("pulls", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rewards", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("experiment_id", "variant_id", name="uq_bandit_state_exp_var"),
        sa.ForeignKeyConstraint(
            ["experiment_id"],
            [f"{FATHER_SCHEMA}.f_experiments.id"],
            name="fk_bandit_state_experiment"
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            [f"{FATHER_SCHEMA}.f_experiment_variants.id"],
            name="fk_bandit_state_variant"
        ),
        **schema_arg,
    )

    # ============================================================
    # 2. f_bandit_allocation_log - allocation history
    # ============================================================
    op.create_table(
        "f_bandit_allocation_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.Integer(), nullable=False),
        sa.Column("variant_id", sa.Integer(), nullable=False),
        sa.Column("allocation_probability", sa.Float(), nullable=False),
        sa.Column("method", sa.String(50), nullable=False),  # 'thompson', 'epsilon_greedy', 'ucb', etc.
        sa.Column("context", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.Index("ix_bandit_alloc_log_exp", "experiment_id"),
        sa.Index("ix_bandit_alloc_log_exp_created", "experiment_id", "created_at"),
        sa.ForeignKeyConstraint(
            ["experiment_id"],
            [f"{FATHER_SCHEMA}.f_experiments.id"],
            name="fk_bandit_alloc_log_experiment"
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            [f"{FATHER_SCHEMA}.f_experiment_variants.id"],
            name="fk_bandit_alloc_log_variant"
        ),
        **schema_arg,
    )

    # ============================================================
    # 3. Add columns to f_experiments (5 columns)
    # ============================================================
    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("bandit_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column("bandit_type", sa.String(20), nullable=True))
        batch_op.add_column(sa.Column("bandit_config", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("burn_in_pulls", sa.Integer(), nullable=False, server_default="10"))
        batch_op.add_column(sa.Column("exploitation_threshold", sa.Float(), nullable=False, server_default="0.95"))

    # ============================================================
    # 4. Add column to f_experiment_variants (1 column)
    # ============================================================
    with op.batch_alter_table("f_experiment_variants", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("bandit_reward_type", sa.String(50), nullable=True))


def downgrade() -> None:
    fs = None if _is_sqlite() else FATHER_SCHEMA

    # Drop columns from f_experiment_variants
    with op.batch_alter_table("f_experiment_variants", schema=fs) as batch_op:
        batch_op.drop_column("bandit_reward_type")

    # Drop columns from f_experiments
    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.drop_column("exploitation_threshold")
        batch_op.drop_column("burn_in_pulls")
        batch_op.drop_column("bandit_config")
        batch_op.drop_column("bandit_type")
        batch_op.drop_column("bandit_enabled")

    # Drop tables in reverse order
    schema = FATHER_SCHEMA if not _is_sqlite() else None
    op.drop_table("f_bandit_allocation_log", schema=schema)
    op.drop_table("f_bandit_state", schema=schema)
