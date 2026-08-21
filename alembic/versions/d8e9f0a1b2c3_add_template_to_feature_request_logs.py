"""feature_request_logs: template kolona + backfill iz child_bot_id prefiksa

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
Create Date: 2026-08-21 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "d8e9f0a1b2c3"
down_revision: Union[str, Sequence[str], None] = "c7d8e9f0a1b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GODFATHER_SCHEMA = "godfather"


def upgrade() -> None:
    conn = op.get_bind()
    existing = {c["name"] for c in sa.inspect(conn).get_columns("feature_request_logs")}
    if "template" not in existing:
        with op.batch_alter_table("feature_request_logs") as batch_op:
            batch_op.add_column(
                sa.Column("template", sa.String(255), nullable=False, server_default="")
            )

    is_sqlite = conn.dialect.name == "sqlite"
    if is_sqlite:
        op.execute(
            "UPDATE feature_request_logs "
            "SET template = substr(child_bot_id, 1, instr(child_bot_id, '-') - 1) "
            "WHERE instr(child_bot_id, '-') > 1"
        )
    else:
        op.execute(
            f"UPDATE {GODFATHER_SCHEMA}.feature_request_logs "
            "SET template = split_part(child_bot_id, '-', 1)"
        )


def downgrade() -> None:
    with op.batch_alter_table("feature_request_logs") as batch_op:
        batch_op.drop_column("template")
