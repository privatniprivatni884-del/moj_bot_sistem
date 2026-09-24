"""add golden_set to optimizer_change_proposals

Revision ID: 2f288317f875
Revises: 20260912_084732
Create Date: 2026-09-12 23:54:09.967733

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = '2f288317f875'
down_revision: Union[str, Sequence[str], None] = '20260912_084732'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {}
    return {"schema": FATHER_SCHEMA}


def upgrade() -> None:
    _schema_arg()
    with op.batch_alter_table("f_optimizer_change_proposals", schema=FATHER_SCHEMA if not _is_sqlite() else None) as batch_op:
        batch_op.add_column(sa.Column("golden_set", sa.String(100), nullable=True))


def downgrade() -> None:
    _schema_arg()
    with op.batch_alter_table("f_optimizer_change_proposals", schema=FATHER_SCHEMA if not _is_sqlite() else None) as batch_op:
        batch_op.drop_column("golden_set")

