"""Create golden_set_metadata table + add version_id columns

Revision ID: 20260925_01
Revises: 20260924_120000
Create Date: 2026-09-25
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20260925_01"
down_revision: Union[str, Sequence[str], None] = "20260924_120000"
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
    schema_arg = _schema_arg()

    # Create golden_set_metadata table
    op.create_table(
        "f_golden_set_metadata",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("version", sa.String(20), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=True),
        sa.Column("author", sa.String(50), nullable=False, server_default="system"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("deprecated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", "version", name="uq_golden_set_name_version"),
        **schema_arg,
    )

    # Add golden_set_version_id column to f_optimizer_change_proposals
    op.execute(
        sa.text(
            'ALTER TABLE f_optimizer_change_proposals ADD COLUMN golden_set_version_id INTEGER'
        ).execution_options(autocommit=True)
    )

    # Add golden_set_version_id column to f_proactive_kb_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_proactive_kb_queue ADD COLUMN golden_set_version_id INTEGER'
        ).execution_options(autocommit=True)
    )

    # Add golden_set_version_id column to f_cross_bot_review_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_cross_bot_review_queue ADD COLUMN golden_set_version_id INTEGER'
        ).execution_options(autocommit=True)
    )

    # Insert seed row for existing booking_v1 golden set
    op.execute(
        sa.text(
            "INSERT INTO f_golden_set_metadata (name, version, description, author, is_active) "
            "VALUES ('booking_v1', '1.0.0', 'Original booking golden set', 'system', true)"
        ).execution_options(autocommit=True)
    )


def downgrade() -> None:
    schema_arg = _schema_arg()

    # Drop golden_set_version_id columns
    op.execute(
        sa.text(
            'ALTER TABLE f_cross_bot_review_queue DROP COLUMN golden_set_version_id'
        ).execution_options(autocommit=True)
    )
    op.execute(
        sa.text(
            'ALTER TABLE f_proactive_kb_queue DROP COLUMN golden_set_version_id'
        ).execution_options(autocommit=True)
    )
    op.execute(
        sa.text(
            'ALTER TABLE f_optimizer_change_proposals DROP COLUMN golden_set_version_id'
        ).execution_options(autocommit=True)
    )

    # Drop golden_set_metadata table
    op.drop_table("f_golden_set_metadata", **schema_arg)
