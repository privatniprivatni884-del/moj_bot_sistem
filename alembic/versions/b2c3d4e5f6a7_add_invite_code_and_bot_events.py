"""add employee invite_code and bot events

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-07-31 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("employees") as batch_op:
        batch_op.add_column(sa.Column("invite_code", sa.String(length=64), nullable=True))
        batch_op.create_unique_constraint("uq_employees_invite_code", ["invite_code"])

    op.create_table(
        "bot_events",
        sa.Column("bot_id", sa.String(length=255), nullable=False),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("payload_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        **({"schema": "father"} if op.get_bind().dialect.name != "sqlite" else {}),
    )
    op.create_index("ix_bot_events_bot_id", "bot_events", ["bot_id"], **({"schema": "father"} if op.get_bind().dialect.name != "sqlite" else {}))


def downgrade() -> None:
    op.drop_index("ix_bot_events_bot_id", table_name="bot_events")
    op.drop_table("bot_events")
    with op.batch_alter_table("employees") as batch_op:
        batch_op.drop_constraint("uq_employees_invite_code", type_="unique")
        batch_op.drop_column("invite_code")
