"""add golden_set columns to proposals and queues

Revision ID: 4e607cea3b3b
Revises: 597148317f0b
Create Date: 2026-09-14 20:12:09.153282

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '4e607cea3b3b'
down_revision: Union[str, Sequence[str], None] = '597148317f0b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add golden_set columns to review queues (SI-6/7 eval gate)."""
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    is_sqlite = conn.dialect.name == "sqlite"
    
    # f_proactive_kb_queue
    if is_sqlite:
        if "f_proactive_kb_queue" in inspector.get_table_names():
            op.add_column(
                "f_proactive_kb_queue",
                sa.Column("golden_set", sa.String(100), nullable=True),
            )
    else:
        if "f_proactive_kb_queue" in inspector.get_table_names(schema="father"):
            op.add_column(
                "f_proactive_kb_queue",
                sa.Column("golden_set", sa.String(100), nullable=True),
                schema="father",
            )
    
    # f_cross_bot_review_queue
    if is_sqlite:
        if "f_cross_bot_review_queue" in inspector.get_table_names():
            op.add_column(
                "f_cross_bot_review_queue",
                sa.Column("golden_set", sa.String(100), nullable=True),
            )
    else:
        if "f_cross_bot_review_queue" in inspector.get_table_names(schema="father"):
            op.add_column(
                "f_cross_bot_review_queue",
                sa.Column("golden_set", sa.String(100), nullable=True),
                schema="father",
            )


def downgrade() -> None:
    """Remove golden_set columns."""
    op.drop_column("f_proactive_kb_queue", "golden_set", schema="father")
    op.drop_column("f_cross_bot_review_queue", "golden_set", schema="father")
