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


def _table_exists(conn, table: str) -> bool:
    """True if the table already exists (father schema on PG, plain on sqlite)."""
    is_sqlite = conn.dialect.name == "sqlite"
    insp = sa.inspect(conn)
    try:
        if is_sqlite:
            return table in insp.get_table_names()
        return table in insp.get_table_names(schema=FATHER_SCHEMA)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}

    # Idempotentno: tabelu moze vec da je kreirao prethodni alignment
    # migration (c7d8e9f0a1b2) iz model metadata — preskoci ako postoji.
    if not _table_exists(conn, "f_outcome_measurements"):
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
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_f_outcome_meas_decision "
            "ON f_outcome_measurements (decision_id)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_f_outcome_meas_bot "
            "ON f_outcome_measurements (bot_id)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_f_outcome_meas_status "
            "ON f_outcome_measurements (outcome_status)"
        )
    else:
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_f_outcome_meas_decision "
            f"ON {FATHER_SCHEMA}.f_outcome_measurements (decision_id)"
        )
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_f_outcome_meas_bot "
            f"ON {FATHER_SCHEMA}.f_outcome_measurements (bot_id)"
        )
        op.execute(
            f"CREATE INDEX IF NOT EXISTS ix_f_outcome_meas_status "
            f"ON {FATHER_SCHEMA}.f_outcome_measurements (outcome_status)"
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.execute("DROP INDEX IF EXISTS ix_f_outcome_meas_status")
        op.execute("DROP INDEX IF EXISTS ix_f_outcome_meas_bot")
        op.execute("DROP INDEX IF EXISTS ix_f_outcome_meas_decision")
    else:
        op.execute(f"DROP INDEX IF EXISTS {FATHER_SCHEMA}.ix_f_outcome_meas_status")
        op.execute(f"DROP INDEX IF EXISTS {FATHER_SCHEMA}.ix_f_outcome_meas_bot")
        op.execute(f"DROP INDEX IF EXISTS {FATHER_SCHEMA}.ix_f_outcome_meas_decision")
    op.execute(
        "DROP TABLE IF EXISTS f_outcome_measurements"
        if is_sqlite
        else f"DROP TABLE IF EXISTS {FATHER_SCHEMA}.f_outcome_measurements"
    )
