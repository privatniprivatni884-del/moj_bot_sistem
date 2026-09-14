"""add golden_set columns to proposals and queues

Revision ID: 4e607cea3b3b
Revises: 597148317f0b
Create Date: 2026-09-14 20:12:09.153282

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4e607cea3b3b'
down_revision: Union[str, Sequence[str], None] = '597148317f0b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add golden_set columns to proposals and review queues (SI-6/7 eval gate)."""
    # f_optimizer_change_proposals
    op.add_column(
        "f_optimizer_change_proposals",
        sa.Column("golden_set", sa.String(100), nullable=True),
        schema="father",
    )
    # f_proactive_kb_queue
    op.add_column(
        "f_proactive_kb_queue",
        sa.Column("golden_set", sa.String(100), nullable=True),
        schema="father",
    )
    # f_cross_bot_review_queue
    op.add_column(
        "f_cross_bot_review_queue",
        sa.Column("golden_set", sa.String(100), nullable=True),
        schema="father",
    )


def downgrade() -> None:
    """Remove golden_set columns."""
    op.drop_column("f_optimizer_change_proposals", "golden_set", schema="father")
    op.drop_column("f_proactive_kb_queue", "golden_set", schema="father")
    op.drop_column("f_cross_bot_review_queue", "golden_set", schema="father")
