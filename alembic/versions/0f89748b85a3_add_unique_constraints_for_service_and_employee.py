"""add unique constraints for service and employee_service

Revision ID: 0f89748b85a3
Revises: e3f4a5b6c7d8
Create Date: 2026-10-06

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0f89748b85a3'
down_revision: Union[str, Sequence[str], None] = 'e3f4a5b6c7d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add unique constraint on Service (owner_id, name)
    op.create_unique_constraint(
        'uq_service_owner_name',
        'services',
        ['owner_id', 'name'],
        schema='father'
    )
    
    # Add unique constraint on EmployeeService (employee_id, service_id)
    op.create_unique_constraint(
        'uq_employee_service',
        'employee_services',
        ['employee_id', 'service_id'],
        schema='father'
    )


def downgrade() -> None:
    op.drop_constraint('uq_service_owner_name', 'services', schema='father', type_='unique')
    op.drop_constraint('uq_employee_service', 'employee_services', schema='father', type_='unique')
