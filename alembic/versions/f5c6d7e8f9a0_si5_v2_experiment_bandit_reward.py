"""SI-5 v2: add bandit_reward_type to Experiment

Revision ID: f5c6d7e8f9a0
Revises: f4b5c6d7e8f9
Create Date: 2026-09-02

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f5c6d7e8f9a0"
down_revision: Union[str, Sequence[str], None] = "f4b5c6d7e8f9"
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

    # Add bandit_reward_type to f_experiments
    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("bandit_reward_type", sa.String(50), nullable=True))


def downgrade() -> None:
    fs = None if _is_sqlite() else FATHER_SCHEMA

    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.drop_column("bandit_reward_type")
