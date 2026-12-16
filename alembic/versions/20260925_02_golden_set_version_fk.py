"""Backfill golden_set_version_id + add FK constraints

Revision ID: 20260925_02
Revises: 20260925_01
Create Date: 2026-09-25
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20260925_02"
down_revision: Union[str, Sequence[str], None] = "20260925_01"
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
    # Backfill golden_set_version_id from golden_set name for all 3 tables
    # Using the seed row: name='booking_v1', version='1.0.0'

    # f_optimizer_change_proposals
    op.execute(
        sa.text("""
            UPDATE f_optimizer_change_proposals
            SET golden_set_version_id = (
                SELECT id FROM f_golden_set_metadata
                WHERE name = f_optimizer_change_proposals.golden_set
                  AND version = '1.0.0'
                LIMIT 1
            )
            WHERE golden_set IS NOT NULL
        """).execution_options(autocommit=True)
    )

    # f_proactive_kb_queue
    op.execute(
        sa.text("""
            UPDATE f_proactive_kb_queue
            SET golden_set_version_id = (
                SELECT id FROM f_golden_set_metadata
                WHERE name = f_proactive_kb_queue.golden_set
                  AND version = '1.0.0'
                LIMIT 1
            )
            WHERE golden_set IS NOT NULL
        """).execution_options(autocommit=True)
    )

    # f_cross_bot_review_queue
    op.execute(
        sa.text("""
            UPDATE f_cross_bot_review_queue
            SET golden_set_version_id = (
                SELECT id FROM f_golden_set_metadata
                WHERE name = f_cross_bot_review_queue.golden_set
                  AND version = '1.0.0'
                LIMIT 1
            )
            WHERE golden_set IS NOT NULL
        """).execution_options(autocommit=True)
    )

    # Add FK constraints - use batch mode for SQLite
    if _is_sqlite():
        with op.batch_alter_table("f_optimizer_change_proposals", **_schema_arg()) as batch_op:
            batch_op.create_foreign_key(
                "fk_optimizer_change_proposals_golden_set_version",
                "f_golden_set_metadata",
                ["golden_set_version_id"],
                ["id"],
                ondelete="RESTRICT",
            )
        with op.batch_alter_table("f_proactive_kb_queue", **_schema_arg()) as batch_op:
            batch_op.create_foreign_key(
                "fk_proactive_kb_queue_golden_set_version",
                "f_golden_set_metadata",
                ["golden_set_version_id"],
                ["id"],
                ondelete="RESTRICT",
            )
        with op.batch_alter_table("f_cross_bot_review_queue", **_schema_arg()) as batch_op:
            batch_op.create_foreign_key(
                "fk_cross_bot_review_queue_golden_set_version",
                "f_golden_set_metadata",
                ["golden_set_version_id"],
                ["id"],
                ondelete="RESTRICT",
            )
    else:
        # For PostgreSQL, use fully qualified table names (schema.table)
        # to avoid dialect-specific argument issues
        op.create_foreign_key(
            "fk_optimizer_change_proposals_golden_set_version",
            "f_optimizer_change_proposals",
            f"{FATHER_SCHEMA}.f_golden_set_metadata",
            ["golden_set_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_foreign_key(
            "fk_proactive_kb_queue_golden_set_version",
            "f_proactive_kb_queue",
            f"{FATHER_SCHEMA}.f_golden_set_metadata",
            ["golden_set_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_foreign_key(
            "fk_cross_bot_review_queue_golden_set_version",
            "f_cross_bot_review_queue",
            f"{FATHER_SCHEMA}.f_golden_set_metadata",
            ["golden_set_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    schema_arg = _schema_arg()

    if _is_sqlite():
        with op.batch_alter_table("f_cross_bot_review_queue", **schema_arg) as batch_op:
            batch_op.drop_constraint("fk_cross_bot_review_queue_golden_set_version", type_="foreignkey")
        with op.batch_alter_table("f_proactive_kb_queue", **schema_arg) as batch_op:
            batch_op.drop_constraint("fk_proactive_kb_queue_golden_set_version", type_="foreignkey")
        with op.batch_alter_table("f_optimizer_change_proposals", **schema_arg) as batch_op:
            batch_op.drop_constraint("fk_optimizer_change_proposals_golden_set_version", type_="foreignkey")
    else:
        op.drop_constraint(
            "fk_cross_bot_review_queue_golden_set_version",
            "f_cross_bot_review_queue",
            type_="foreignkey",
            **schema_arg,
        )
        op.drop_constraint(
            "fk_proactive_kb_queue_golden_set_version",
            "f_proactive_kb_queue",
            type_="foreignkey",
            **schema_arg,
        )
        op.drop_constraint(
            "fk_optimizer_change_proposals_golden_set_version",
            "f_optimizer_change_proposals",
            type_="foreignkey",
            **schema_arg,
        )