#!/usr/bin/env python3
"""Create migration for monthly_reports and supervisor_reports tables"""

import os
import hashlib
import time
from datetime import datetime

# Generate revision ID
rev_id = hashlib.md5(f"add_monthly_and_supervisor_reports_{time.time()}".encode()).hexdigest()[:12]

# Create the migration file content
migration_content = f'''"""add monthly_reports and supervisor_reports tables

Revision ID: {rev_id}
Revises: 013_human_tasks
Create Date: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = '{rev_id}'
down_revision: Union[str, Sequence[str], None] = '013_human_tasks'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {{}}
    return {{"schema": "father"}}


def upgrade() -> None:
    schema_arg = _schema_arg()

    # MonthlyReport table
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
        **{{"schema": "father"}},
    )
    op.create_index("ix_monthly_reports_bot_id", "monthly_reports", ["bot_id"], **{{"schema": "father"}})
    op.create_index("ix_monthly_reports_month", "monthly_reports", ["month"], **{{"schema": "father"}})

    # SupervisorReport table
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
        sa.Column("details_json", sa.Text(), default="{{}}"),
        sa.PrimaryKeyConstraint("id"),
        **{{"schema": "father"}},
    )
    op.create_index("ix_supervisor_reports_period", "supervisor_reports", ["period"], **{{"schema": "father"}})


def downgrade() -> None:
    schema_arg = {{"schema": "father"}}
    op.drop_index("ix_supervisor_reports_period", table_name="supervisor_reports", **{{"schema": "father"}})
    op.drop_table("supervisor_reports", **{{"schema": "father"}})
    op.drop_index("ix_monthly_reports_month", table_name="monthly_reports", **{{"schema": "father"}})
    op.drop_index("ix_monthly_reports_bot_id", table_name="monthly_reports", **{{"schema": "father"}})
    op.drop_table("monthly_reports", **{{"schema": "father"}})
'''

# Write the migration file
timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
rev_id = "add_monthly_supervisor_reports"
filename = f"alembic/versions/{datetime.now().strftime('%Y%m%d_%H%M%S')}_add_monthly_reports_and_supervisor_reports.py"

with open(f"alembic/versions/{datetime.now().strftime('%Y%m%d_%H%M%S')}_add_monthly_reports_and_supervisor_reports.py", 'w') as f:
    f.write(migration_content.format(rev_id="add_monthly_supervisor_reports"))

print("Migration file created!")
PYEOF