"""add kb next_retry_at + proactive_kb_config table.

Revision ID: 011_add_kb_next_retry_and_config
Revises: 010_add_experiment_audit_trail
Create Date: 2026-09-11
"""
import sqlalchemy as sa

from alembic import op

revision = "011_add_kb_next_retry_and_config"
down_revision = "010_add_experiment_audit_trail"
branch_labels = None
depends_on = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_proactive_kb_queue", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index("ix_proactive_kb_queue_status_retry", ["status", "next_retry_at"])
    op.create_table(
        "f_proactive_kb_config",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id"),
        **({"schema": "father"} if not _is_sqlite() else {}),
    )
    op.create_index(
        "ix_proactive_kb_config_bot",
        "f_proactive_kb_config",
        ["bot_id"],
        schema=("father" if not _is_sqlite() else None),
    )


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"
    with op.batch_alter_table("f_proactive_kb_queue", schema=fs) as batch_op:
        batch_op.drop_index("ix_proactive_kb_queue_status_retry")
        batch_op.drop_column("next_retry_at")
    op.drop_table("f_proactive_kb_config", schema=fs)
