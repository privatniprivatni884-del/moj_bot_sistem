"""add rpt4_rpt6 indexes and golden_set column

Revision ID: 597148317f0b
Revises: 2f288317f875
Create Date: 2026-09-13 11:26:15.326978

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '597148317f0b'
down_revision: Union[str, Sequence[str], None] = '2f288317f875'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {}
    return {"schema": FATHER_SCHEMA}


def upgrade() -> None:
    schema_arg = _schema_arg()

    # Indexes for RPT-4, RPT-5, RPT-6 performance
    op.create_index(
        "ix_appointments_service_date",
        "appointments",
        ["service_id", "appointment_date"],
        **schema_arg,
    )
    op.create_index(
        "ix_appointments_employee_date",
        "appointments",
        ["employee_id", "appointment_date"],
        **schema_arg,
    )
    op.create_index(
        "ix_appointments_employee_start",
        "appointments",
        ["employee_id", "start_time"],
        **schema_arg,
    )
    op.create_index(
        "ix_appointments_owner_date_status",
        "appointments",
        ["owner_id", "appointment_date", "status"],
        **schema_arg,
    )


def downgrade() -> None:
    schema_arg = _schema_arg()

    # Drop indexes
    op.drop_index("ix_appointments_owner_date_status", "appointments", **schema_arg)
    op.drop_index("ix_appointments_employee_start", "appointments", **schema_arg)
    op.drop_index("ix_appointments_employee_date", "appointments", **schema_arg)
    op.drop_index("ix_appointments_service_date", "appointments", **schema_arg)

