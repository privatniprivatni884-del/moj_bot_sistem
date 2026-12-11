"""Add human_tasks table for BotOps Human Task Queue.

Revision ID: 013_human_tasks
Revises: f41d791b88fb
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "013_human_tasks"
down_revision = "f41d791b88fb"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    
    # Skip on SQLite - human_tasks uses JSONB and godfather schema
    # Not part of core father/godfather schema test
    if is_sqlite:
        return
    
    op.create_table(
        "human_tasks",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("bot_id", sa.String(64), nullable=False, index=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("priority", sa.String(20), nullable=False, default="medium"),
        sa.Column("status", sa.String(20), nullable=False, default="open"),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("source_ref", sa.String(100), nullable=True),
        sa.Column("assignee_id", sa.Integer, nullable=True),
        sa.Column("assignee_type", sa.String(20), nullable=True),
        sa.Column("payload", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        schema="godfather",
    )
    op.create_index("ix_human_tasks_bot_status", "human_tasks", ["bot_id", "status"], schema="godfather")
    op.create_index("ix_human_tasks_assignee", "human_tasks", ["assignee_id", "assignee_type"], schema="godfather")


def downgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        return
    op.drop_table("human_tasks", schema="godfather")
