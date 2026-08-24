"""add onboarding_complete to owner

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a3b4
Create Date: 2026-08-24

"""
import sqlalchemy as sa
from sqlalchemy import text

from alembic import op

revision = "d9e0f1a2b3c4"
down_revision = "c8d9e0f1a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "owner",
        sa.Column("onboarding_complete", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema="child"
    )

    op.execute(text("""
        UPDATE "child".owner
        SET onboarding_complete = TRUE
        WHERE id IN (
            SELECT DISTINCT o.id
            FROM "child".owner o
            JOIN "child".service s ON s.owner_id = o.id
            JOIN "child".schedule sch ON sch.owner_id = o.id
        )
    """))


def downgrade() -> None:
    op.drop_column("owner", "onboarding_complete", schema="child")
