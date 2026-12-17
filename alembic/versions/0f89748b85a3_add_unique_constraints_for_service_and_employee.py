"""add unique constraints for service and employee_service

Revision ID: 0f89748b85a3
Revises: e3f4a5b6c7d8
Create Date: 2026-10-06

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy import inspect

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0f89748b85a3'
down_revision: Union[str, Sequence[str], None] = 'e3f4a5b6c7d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _constraint_exists(conn, table_name: str, constraint_name: str, schema: str | None = None) -> bool:
    """Check if a unique constraint exists on a table."""
    insp = inspect(conn)
    try:
        constraints = insp.get_unique_constraints(table_name, schema=schema)
        return any(c['name'] == constraint_name for c in constraints)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    fs = None if is_sqlite else "father"

    # Add unique constraint on Service (owner_id, name) - idempotent
    if not _constraint_exists(conn, 'services', 'uq_service_owner_name', schema=fs):
        op.create_unique_constraint(
            'uq_service_owner_name',
            'services',
            ['owner_id', 'name'],
            schema=fs
        )

    # Add unique constraint on EmployeeService (employee_id, service_id) - idempotent
    if not _constraint_exists(conn, 'employee_services', 'uq_employee_service', schema=fs):
        op.create_unique_constraint(
            'uq_employee_service',
            'employee_services',
            ['employee_id', 'service_id'],
            schema=fs
        )


def downgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    fs = None if is_sqlite else "father"
    op.drop_constraint('uq_service_owner_name', 'services', schema=fs, type_='unique')
    op.drop_constraint('uq_employee_service', 'employee_services', schema=fs, type_='unique')