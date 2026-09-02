"""SI-5 v2: add bandit state extensions (Gaussian TS, UCB, Contextual)

Revision ID: f4b5c6d7e8f9
Revises: f3a4b5c6d7e8
Create Date: 2026-09-02

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f4b5c6d7e8f9"
down_revision: Union[str, Sequence[str], None] = "f3a4b5c6d7e8"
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

    # Add template column to f_experiments
    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("template", sa.String(255), nullable=True))

    # Add columns to f_bandit_state for Gaussian TS, UCB, Contextual
    with op.batch_alter_table("f_bandit_state", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("mu", sa.Float(), nullable=False, server_default="0.0"))
        batch_op.add_column(sa.Column("sigma2", sa.Float(), nullable=False, server_default="1.0"))
        batch_op.add_column(sa.Column("n_obs", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("ucb_sum_rewards", sa.Float(), nullable=False, server_default="0.0"))
        batch_op.add_column(sa.Column("ucb_n_pulls", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("contextual_A", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("contextual_b", sa.JSON(), nullable=True))


def downgrade() -> None:
    fs = None if _is_sqlite() else FATHER_SCHEMA

    with op.batch_alter_table("f_bandit_state", schema=fs) as batch_op:
        batch_op.drop_column("contextual_b")
        batch_op.drop_column("contextual_A")
        batch_op.drop_column("ucb_n_pulls")
        batch_op.drop_column("ucb_sum_rewards")
        batch_op.drop_column("n_obs")
        batch_op.drop_column("sigma2")
        batch_op.drop_column("mu")

    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.drop_column("template")
