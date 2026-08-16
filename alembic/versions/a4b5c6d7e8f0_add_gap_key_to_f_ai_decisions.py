"""selfimprove: gap_key kolona + parcijalni unikatan pending indeks

Revision ID: a4b5c6d7e8f0
Revises: abcdef123456
Create Date: 2026-08-16 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "a4b5c6d7e8f0"
down_revision: Union[str, Sequence[str], None] = "abcdef123456"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"
UQ_CONTENT_GAP_PENDING = "uq_f_ai_decisions_gap_key_pending"


def upgrade() -> None:
    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.add_column(sa.Column("gap_key", sa.String(255), nullable=True))

    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.execute(
            f"CREATE UNIQUE INDEX {UQ_CONTENT_GAP_PENDING} "
            "ON f_ai_decisions (gap_key) WHERE status = 'pending'"
        )
    else:
        op.execute(
            f"CREATE UNIQUE INDEX {UQ_CONTENT_GAP_PENDING} "
            f"ON {FATHER_SCHEMA}.f_ai_decisions (gap_key) WHERE status = 'pending'"
        )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    index_name = (
        UQ_CONTENT_GAP_PENDING if is_sqlite else f"{FATHER_SCHEMA}.{UQ_CONTENT_GAP_PENDING}"
    )
    op.execute(f"DROP INDEX IF EXISTS {index_name}")

    with op.batch_alter_table("f_ai_decisions") as batch_op:
        batch_op.drop_column("gap_key")
