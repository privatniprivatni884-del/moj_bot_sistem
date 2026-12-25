"""add father schema bot tables: bot_registry, bot_events

Revision ID: add_father_bot_tables
Revises: add_godfather_schema_tables
Create Date: 2026-11-24 00:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = 'add_godfather_bot_tables'
down_revision: Union[str, Sequence[str], None] = 'add_godfather_schema_tables'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {}
    return {"schema": "father"}


def _table_exists(table_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return table_name in inspector.get_table_names()


def upgrade() -> None:
    schema_arg = _schema_arg()

    # bot_registry table in father schema - idempotent
    if not _table_exists("bot_registry"):
        op.create_table(
            "bot_registry",
            sa.Column("bot_id", sa.String(255), nullable=False),
            sa.Column("token_encrypted", sa.String(255), nullable=False),
            sa.Column("owner_telegram_id", sa.BigInteger(), nullable=False),
            sa.Column("template", sa.String(255), default=""),
            sa.Column("status", sa.String(20), default="active"),
            sa.Column("last_report_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_event_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_analyzed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("is_active", sa.Boolean(), default=True),
            sa.Column("cross_learning_enabled", sa.Boolean(), default=True, server_default=sa.text("true")),
            sa.Column("industry_category", sa.String(100), nullable=True),
            sa.Column("language_preference", sa.String(10), nullable=True),
            sa.Column("privacy_kb_propagation", sa.Boolean(), default=True, server_default=sa.text("true")),
            sa.Column("privacy_schedule_mining", sa.Boolean(), default=True, server_default=sa.text("true")),
            sa.Column("privacy_missing_service", sa.Boolean(), default=True, server_default=sa.text("true")),
            sa.Column("cross_template_enabled", sa.Boolean(), default=False, server_default=sa.text("false")),
            sa.Column("experiment_bucket", sa.String(20), nullable=True),
            sa.Column("father_id", sa.String(255), nullable=True),
            sa.PrimaryKeyConstraint("bot_id"),
            **schema_arg,
        )
        op.create_index("ix_bot_registry_father_id", "bot_registry", ["father_id"], **schema_arg)
        op.create_index("ix_bot_registry_status", "bot_registry", ["status"], **schema_arg)

    # bot_events table in father schema - idempotent
    if not _table_exists("bot_events"):
        op.create_table(
            "bot_events",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
            sa.Column("bot_id", sa.String(255), nullable=False),
            sa.Column("event_type", sa.String(50), nullable=False),
            sa.Column("payload_json", sa.Text(), server_default="{}", nullable=False),
            sa.Column("event_key", sa.String(64), nullable=True),
            sa.Column("processed", sa.Boolean(), default=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("bot_id", "event_key", name="uq_bot_events_bot_id_event_key"),
            **schema_arg,
        )
        op.create_index("ix_bot_events_bot_id", "bot_events", ["bot_id"], **schema_arg)
        op.create_index("ix_bot_events_event_key", "bot_events", ["event_key"], **schema_arg)


def downgrade() -> None:
    schema_arg = {"schema": "father"} if not _is_sqlite() else {}
    op.drop_index("ix_bot_events_event_key", table_name="bot_events", **schema_arg)
    op.drop_index("ix_bot_events_bot_id", table_name="bot_events", **schema_arg)
    op.drop_table("bot_events", **schema_arg)
    op.drop_index("ix_bot_registry_status", table_name="bot_registry", **schema_arg)
    op.drop_index("ix_bot_registry_father_id", table_name="bot_registry", **schema_arg)
    op.drop_table("bot_registry", **schema_arg)
