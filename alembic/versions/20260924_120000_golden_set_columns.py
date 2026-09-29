"""Add golden_set columns to optimizer_change_proposals, proactive_kb_queue, cross_bot_review_queue

Revision ID: 20260924_120000
Revises: 20260922_120001
Create Date: 2026-09-24
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20260924_120000"
down_revision: Union[str, Sequence[str], None] = "20260922_120001"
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
# schema_arg = _schema_arg()  # unused with raw ALTER TABLE

    # Add golden_set column to f_optimizer_change_proposals
    op.execute(
        sa.text(
            'ALTER TABLE f_optimizer_change_proposals ADD COLUMN golden_set VARCHAR(100)'
        ).execution_options(autocommit=True)
    )

    # Add golden_set column to f_proactive_kb_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_proactive_kb_queue ADD COLUMN golden_set VARCHAR(100)'
        ).execution_options(autocommit=True)
    )

    # Add golden_set column to f_cross_bot_review_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_cross_bot_review_queue ADD COLUMN golden_set VARCHAR(100)'
        ).execution_options(autocommit=True)
    )


def downgrade() -> None:
# schema_arg = _schema_arg()  # unused with raw ALTER TABLE

    # Drop golden_set column from f_optimizer_change_proposals
    op.execute(
        sa.text(
            'ALTER TABLE f_optimizer_change_proposals DROP COLUMN golden_set'
        ).execution_options(autocommit=True)
    )

    # Drop golden_set column from f_proactive_kb_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_proactive_kb_queue DROP COLUMN golden_set'
        ).execution_options(autocommit=True)
    )

    # Drop golden_set column from f_cross_bot_review_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_cross_bot_review_queue DROP COLUMN golden_set'
        ).execution_options(autocommit=True)
    )
