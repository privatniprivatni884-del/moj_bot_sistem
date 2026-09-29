"""add golden_set_metadata and evaluation_history tables

Revision ID: 9200748ae5b0
Revises: 4e607cea3b3b
Create Date: 2026-09-15 16:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9200748ae5b0"
down_revision: Union[str, Sequence[str], None] = "4e607cea3b3b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def _schema_arg() -> dict:
    return {"schema": "father"} if not _is_sqlite() else {}


def upgrade() -> None:
    """Create golden_set_metadata and evaluation_history tables."""
    is_sqlite = op.get_bind().dialect.name == "sqlite"

    # Use JSON for SQLite, JSONB for Postgres
    _json_type = sa.JSON if is_sqlite else postgresql.JSONB

    # golden_set_metadata table
    op.create_table(
        "golden_set_metadata",
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("version", sa.String(20), nullable=False, server_default="1.0.0"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("tags", sa.JSON, nullable=True, server_default="[]"),
        sa.Column("author", sa.String(100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deprecated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.PrimaryKeyConstraint("name"),
        **_schema_arg(),
    )

    # evaluation_history table
    op.create_table(
        "evaluation_history",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("variant_id", sa.BigInteger(), nullable=False),
        sa.Column("golden_set_name", sa.String(100), nullable=False),
        sa.Column("golden_set_version", sa.String(20), nullable=False),
        sa.Column("result", sa.JSON, nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("evaluated_by", sa.String(50), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        **_schema_arg(),
    )

    # Indexes for evaluation_history
    schema = None if op.get_bind().dialect.name == "sqlite" else "father"
    op.create_index(
        "ix_evaluation_history_experiment_id",
        "evaluation_history",
        ["experiment_id"],
        schema=schema,
    )
    op.create_index(
        "ix_evaluation_history_variant_id",
        "evaluation_history",
        ["variant_id"],
        schema=schema,
    )
    op.create_index(
        "ix_evaluation_history_golden_set_name",
        "evaluation_history",
        ["golden_set_name"],
        schema=schema,
    )
    op.create_index(
        "ix_evaluation_history_evaluated_at",
        "evaluation_history",
        ["evaluated_at"],
        schema=schema,
    )


def downgrade() -> None:
    """Drop golden_set_metadata and evaluation_history tables."""
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema = None if is_sqlite else "father"

    op.drop_index("ix_evaluation_history_evaluated_at", "evaluation_history", schema=schema)
    op.drop_index("ix_evaluation_history_golden_set_name", "evaluation_history", schema=schema)
    op.drop_index("ix_evaluation_history_variant_id", "evaluation_history", schema=schema)
    op.drop_index("ix_evaluation_history_experiment_id", "evaluation_history", schema=schema)
    op.drop_table("evaluation_history", schema=schema)
    op.drop_table("golden_set_metadata", schema=schema)
