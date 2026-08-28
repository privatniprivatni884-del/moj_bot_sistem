"""add f_outcome_measurements table

Revision ID: f2b3c4d5e6f7
Revises: e1a2b3c4d5e6
Create Date: 2026-08-28 10:03:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "f2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "e1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    op.create_table(
        "f_outcome_measurements",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=True),
        sa.Column("metric_type", sa.String(50), nullable=False),
        sa.Column("metric_value", sa.Float(), nullable=False),
        sa.Column("measurement_window_days", sa.Integer(), nullable=False),
        sa.Column("sample_before", sa.Integer(), nullable=False),
        sa.Column("sample_after", sa.Integer(), nullable=False),
        sa.Column("p_value", sa.Float(), nullable=True),
        sa.Column("outcome_status", sa.String(20), nullable=True),
        sa.Column(
            "measured_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("details", sa.Text(), server_default="{}", nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **schema_arg,
    )
    if is_sqlite:
        op.create_index("ix_f_outcome_meas_decision", "f_outcome_measurements", ["decision_id"])
        op.create_index("ix_f_outcome_meas_bot", "f_outcome_measurements", ["bot_id"])
        op.create_index("ix_f_outcome_meas_status", "f_outcome_measurements", ["outcome_status"])
    else:
        op.create_index(
            "ix_f_outcome_meas_decision",
            "f_outcome_measurements",
            ["decision_id"],
            schema=FATHER_SCHEMA,
        )
        op.create_index(
            "ix_f_outcome_meas_bot",
            "f_outcome_measurements",
            ["bot_id"],
            schema=FATHER_SCHEMA,
        )
        op.create_index(
            "ix_f_outcome_meas_status",
            "f_outcome_measurements",
            ["outcome_status"],
            schema=FATHER_SCHEMA,
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.drop_index("ix_f_outcome_meas_status", table_name="f_outcome_measurements")
        op.drop_index("ix_f_outcome_meas_bot", table_name="f_outcome_measurements")
        op.drop_index("ix_f_outcome_meas_decision", table_name="f_outcome_measurements")
    else:
        op.drop_index("ix_f_outcome_meas_status", schema=FATHER_SCHEMA)
        op.drop_index("ix_f_outcome_meas_bot", schema=FATHER_SCHEMA)
        op.drop_index("ix_f_outcome_meas_decision", schema=FATHER_SCHEMA)
    op.drop_table("f_outcome_measurements", schema=FATHER_SCHEMA if not is_sqlite else None)
