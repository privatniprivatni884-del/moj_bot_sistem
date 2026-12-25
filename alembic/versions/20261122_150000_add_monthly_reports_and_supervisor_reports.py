"""add monthly_reports and supervisor_reports tables

Revision ID: add_monthly_supervisor_reports
Revises: 013_human_tasks
Create Date: 2026-11-22 15:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = 'add_monthly_supervisor_reports'
down_revision: Union[str, Sequence[str], None] = '013_human_tasks'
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
    is_sqlite = _is_sqlite()

    # MonthlyReport table - idempotent
    if not _table_exists("monthly_reports"):
        op.create_table(
            "monthly_reports",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
            sa.Column("bot_id", sa.String(255), nullable=False),
            sa.Column("month", sa.String(7), nullable=False),
            sa.Column("total_appointments", sa.Integer(), default=0),
            sa.Column("total_revenue", sa.Float(), default=0.0),
            sa.Column("new_clients", sa.Integer(), default=0),
            sa.Column("returning_clients", sa.Integer(), default=0),
            sa.Column("questions_total", sa.Integer(), default=0),
            sa.Column("questions_answered", sa.Integer(), default=0),
            sa.Column("clients_with_bookings", sa.Integer(), default=0),
            sa.Column("clients_with_cancellations", sa.Integer(), default=0),
            sa.Column("cancellation_rate", sa.Float(), nullable=True),
            sa.Column("visited_not_booked", sa.Integer(), default=0),
            sa.Column("visited_clients", sa.Integer(), default=0),
            sa.Column("conversion_rate", sa.Float(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("bot_id", "month", name="uq_monthly_reports_bot_month"),
            **schema_arg,
        )
        op.create_index("ix_monthly_reports_bot_id", "monthly_reports", ["bot_id"], **schema_arg)
        op.create_index("ix_monthly_reports_month", "monthly_reports", ["month"], **schema_arg)

    # SupervisorReport table - idempotent
    if not _table_exists("supervisor_reports"):
        op.create_table(
            "supervisor_reports",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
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
        op.create_index("ix_supervisor_reports_period", "supervisor_reports", ["period"], **schema_arg)


def downgrade() -> None:
    schema_arg = {"schema": "father"}
    op.drop_index("ix_supervisor_reports_period", table_name="supervisor_reports", **({"schema": "father"}))
    op.drop_table("supervisor_reports", **({"schema": "father"}))
    op.drop_index("ix_monthly_reports_month", table_name="monthly_reports", **({"schema": "father"}))
    op.drop_index("ix_monthly_reports_bot_id", table_name="monthly_reports", **({"schema": "father"}))
    op.drop_table("monthly_reports", **({"schema": "father"}))
