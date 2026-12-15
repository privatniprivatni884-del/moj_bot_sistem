"""add cross bot experiment entry table

Revision ID: 006_add_cross_bot_experiment_entry
Revises: 005_add_cohort_extensions
Create Date: 2026-09-05

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "006_add_cross_bot_experiment_entry"
down_revision: Union[str, Sequence[str], None] = "005_add_cohort_extensions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _table_exists(conn, table: str, schema: str | None = None) -> bool:
    """Check if table exists."""
    insp = sa.inspect(conn)
    try:
        return table in insp.get_table_names(schema=schema)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    fs = None if is_sqlite else "father"

    # Idempotent: check if table already exists (created by alignment migration)
    if not _table_exists(conn, "f_cross_bot_experiment_entry", schema=fs):
        op.create_table(
            "f_cross_bot_experiment_entry",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("experiment_id", sa.BigInteger(), nullable=False),
            sa.Column("crossbot_kb_entry_id", sa.BigInteger(), nullable=True),
            sa.Column("variant_id", sa.BigInteger(), nullable=False),
            sa.Column("bucket", sa.String(50), nullable=True),
            sa.Column("assignment_type", sa.String(20), nullable=True),
            sa.Column("bridge_id", sa.BigInteger(), nullable=True),
            sa.Column("template", sa.String(255), nullable=True),
            sa.Column("propagated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("outcome_status", sa.String(20), nullable=True),
            sa.Column("outcome_measured_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            schema=fs,
        )
        op.create_index("ix_cross_bot_exp_entry_exp", "f_cross_bot_experiment_entry", ["experiment_id"], schema=fs)
        op.create_index("ix_cross_bot_exp_entry_kb", "f_cross_bot_experiment_entry", ["crossbot_kb_entry_id"], schema=fs)


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    op.drop_index("ix_cross_bot_exp_entry_kb", table_name="f_cross_bot_experiment_entry", schema=fs)
    op.drop_index("ix_cross_bot_exp_entry_exp", table_name="f_cross_bot_experiment_entry", schema=fs)
    op.drop_table("f_cross_bot_experiment_entry", schema=fs)