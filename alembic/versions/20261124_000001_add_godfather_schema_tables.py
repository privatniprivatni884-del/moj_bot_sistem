"""add godfather schema tables: FatherRegistry, SystemReport, FeatureRequestLog

Revision ID: add_godfather_schema_tables
Revises: add_experiment_tables
Create Date: 2026-11-24 00:00:00

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = 'add_godfather_schema_tables'
down_revision: Union[str, Sequence[str], None] = 'add_experiment_tables'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {}
    return {"schema": "godfather"}


def _table_exists(table_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return table_name in inspector.get_table_names()


def upgrade() -> None:
    schema_arg = _schema_arg()

    # FatherRegistry table - idempotent
    if not _table_exists("father_registry"):
        op.create_table(
            "father_registry",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
            sa.Column("father_id", sa.String(255), nullable=False),
            sa.Column("name", sa.String(255), default=""),
            sa.Column("api_key_hash", sa.String(255), nullable=False),
            sa.Column("status", sa.String(50), default="active"),
            sa.Column("is_active", sa.Boolean(), default=True),
            sa.Column("last_report_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("child_bot_count", sa.Integer(), default=0),
            sa.Column("port", sa.Integer(), nullable=True),
            sa.Column("schema_name", sa.String(255), nullable=True),
            sa.Column("managed_by", sa.String(50), default="static"),
            sa.Column("restart_count", sa.Integer(), default=0),
            sa.Column("restart_window_start", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_restart_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("fail_count", sa.Integer(), default=0),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("father_id", name="uq_father_registry_father_id"),
            **schema_arg,
        )
        op.create_index("ix_father_registry_father_id", "father_registry", ["father_id"], **schema_arg)
        op.create_index("ix_father_registry_status", "father_registry", ["status"], **schema_arg)

    # SystemReport table - idempotent
    if not _table_exists("system_reports"):
        op.create_table(
            "system_reports",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
            sa.Column("father_id", sa.String(255), nullable=False),
            sa.Column("period", sa.String(20), nullable=False),
            sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
            sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
            sa.Column("total_bots", sa.Integer(), default=0),
            sa.Column("total_appointments", sa.Integer(), default=0),
            sa.Column("total_insights", sa.Integer(), default=0),
            sa.Column("total_escalations", sa.Integer(), default=0),
            sa.Column("silent_bots", sa.Integer(), default=0),
            sa.Column("summary", sa.Text(), default=""),
            sa.Column("details_json", sa.Text(), default="{}"),
            sa.PrimaryKeyConstraint("id"),
            **schema_arg,
        )
        op.create_index("ix_system_reports_father_id", "system_reports", ["father_id"], **schema_arg)
        op.create_index("ix_system_reports_period", "system_reports", ["period"], **schema_arg)

    # FeatureRequestLog table - idempotent
    if not _table_exists("feature_request_logs"):
        op.create_table(
            "feature_request_logs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
            sa.Column("father_bot_id", sa.String(255), nullable=False),
            sa.Column("child_bot_id", sa.String(255), nullable=False),
            sa.Column("request_type", sa.String(255), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("template", sa.String(255), default="", server_default=""),
            sa.Column("is_implemented", sa.Boolean(), default=False),
            sa.PrimaryKeyConstraint("id"),
            **schema_arg,
        )
        op.create_index("ix_feature_request_logs_father_bot_id", "feature_request_logs", ["father_bot_id"], **schema_arg)
        op.create_index("ix_feature_request_logs_child_bot_id", "feature_request_logs", ["child_bot_id"], **schema_arg)


def downgrade() -> None:
    schema_arg = {"schema": "godfather"} if not _is_sqlite() else {}
    op.drop_index("ix_feature_request_logs_child_bot_id", table_name="feature_request_logs", **schema_arg)
    op.drop_index("ix_feature_request_logs_father_bot_id", table_name="feature_request_logs", **schema_arg)
    op.drop_table("feature_request_logs", **schema_arg)
    op.drop_index("ix_system_reports_period", table_name="system_reports", **schema_arg)
    op.drop_index("ix_system_reports_father_id", table_name="system_reports", **schema_arg)
    op.drop_table("system_reports", **schema_arg)
    op.drop_index("ix_father_registry_status", table_name="father_registry", **schema_arg)
    op.drop_index("ix_father_registry_father_id", table_name="father_registry", **schema_arg)
    op.drop_table("father_registry", **schema_arg)
