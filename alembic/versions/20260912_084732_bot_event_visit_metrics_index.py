"""add index on bot_event(event_type, created_at) for visit_metrics performance

Revision ID: 20260912_084732
Revises: 011_add_kb_next_retry_and_config
Create Date: 2026-09-12 08:47:32.000000

"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '20260912_084732'
down_revision: Union[str, None] = '011_add_kb_next_retry_and_config'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": "father"} if not is_sqlite else {}
    op.create_index(
        "ix_bot_event_type_created", "f_bot_events",
        ["event_type", "created_at"], **schema_arg
    )


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": "father"} if not is_sqlite else {}
    op.drop_index("ix_bot_event_type_created", "f_bot_events", **schema_arg)
