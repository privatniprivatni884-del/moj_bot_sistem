"""F6-8 father_registry orkestracija kolone

Revision ID: c8d9e0f1a3b4
Revises: d8e9f0a1b2c3
Create Date: 2026-08-23

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c8d9e0f1a3b4"
down_revision: Union[str, Sequence[str], None] = "d8e9f0a1b2c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "father_registry"
GODFATHER_SCHEMA = "godfather"


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    inspector = sa.inspect(conn)
    
    if is_sqlite:
        if TABLE not in inspector.get_table_names():
            return
        existing = {c["name"] for c in inspector.get_columns(TABLE)}
        with op.batch_alter_table(TABLE) as batch_op:
            if "port" not in existing:
                batch_op.add_column(sa.Column("port", sa.Integer(), nullable=True))
            if "schema_name" not in existing:
                batch_op.add_column(
                    sa.Column("schema_name", sa.String(length=63), nullable=True)
                )
            if "managed_by" not in existing:
                batch_op.add_column(
                    sa.Column(
                        "managed_by",
                        sa.String(length=20),
                        server_default="static",
                        nullable=False,
                    )
                )
            if "fail_count" not in existing:
                batch_op.add_column(
                    sa.Column(
                        "fail_count", sa.Integer(), server_default="0", nullable=False
                    )
                )
    else:
        if TABLE not in inspector.get_table_names(schema=GODFATHER_SCHEMA):
            return
        existing = {
            c["name"] for c in inspector.get_columns(TABLE, schema=GODFATHER_SCHEMA)
        }
        if "port" not in existing:
            op.add_column(
                TABLE, sa.Column("port", sa.Integer(), nullable=True), schema=GODFATHER_SCHEMA
            )
        if "schema_name" not in existing:
            op.add_column(
                TABLE,
                sa.Column("schema_name", sa.String(length=63), nullable=True),
                schema=GODFATHER_SCHEMA,
            )
        if "managed_by" not in existing:
            op.add_column(
                TABLE,
                sa.Column(
                    "managed_by",
                    sa.String(length=20),
                    server_default="static",
                    nullable=False,
                ),
                schema=GODFATHER_SCHEMA,
            )
        if "fail_count" not in existing:
            op.add_column(
                TABLE,
                sa.Column("fail_count", sa.Integer(), server_default="0", nullable=False),
                schema=GODFATHER_SCHEMA,
            )


def downgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        with op.batch_alter_table(TABLE) as batch_op:
            batch_op.drop_column("fail_count")
            batch_op.drop_column("managed_by")
            batch_op.drop_column("schema_name")
            batch_op.drop_column("port")
    else:
        op.drop_column(TABLE, "fail_count", schema=GODFATHER_SCHEMA)
        op.drop_column(TABLE, "managed_by", schema=GODFATHER_SCHEMA)
        op.drop_column(TABLE, "schema_name", schema=GODFATHER_SCHEMA)
        op.drop_column(TABLE, "port", schema=GODFATHER_SCHEMA)
