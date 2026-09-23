"""add cohort extensions: experiment columns, assignment_ttl, assignment_type cohort

Revision ID: 005_add_cohort_extensions
Revises: 004_add_cohort_health
Create Date: 2026-09-04

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "005_add_cohort_extensions"
down_revision: Union[str, Sequence[str], None] = "004_add_cohort_health"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


JSONB_VARIANT = postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    fs = None if _is_sqlite() else "father"

    # f_cohort_assignment_ttl
    op.create_table(
        "f_cohort_assignment_ttl",
        sa.Column("experiment_id", sa.BigInteger(), nullable=False),
        sa.Column("cohort_name", sa.String(50), nullable=False),
        sa.Column("ttl_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("reeval_on_expiry", sa.Boolean(), nullable=False, server_default="true"),
        sa.PrimaryKeyConstraint("experiment_id", "cohort_name"),
        sa.ForeignKeyConstraint(["experiment_id"], [f"{fs}.f_experiments.id"]),
        schema=fs,
    )

    # f_experiment new columns
    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.add_column(sa.Column("cohort_enabled", sa.Boolean(), nullable=False, server_default="false"))
        batch_op.add_column(sa.Column("cohort_allocation", JSONB_VARIANT, nullable=True))
        batch_op.add_column(sa.Column("assignment_ttl_days", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("cohort_consistency", sa.Boolean(), nullable=False, server_default="true"))

    # f_experiment_assignments - extend check constraint
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        # For PostgreSQL, alter the check constraint
        op.execute(
            """
            ALTER TABLE father.f_experiment_assignments
            DROP CONSTRAINT IF EXISTS ck_assignment_type;
        """
        )
        op.execute(
            """
            ALTER TABLE father.f_experiment_assignments
            ADD CONSTRAINT ck_assignment_type
            CHECK (assignment_type IN ('bot', 'template', 'user', 'cohort'));
        """
        )


def downgrade() -> None:
    fs = None if _is_sqlite() else "father"

    with op.batch_alter_table("f_experiments", schema=fs) as batch_op:
        batch_op.drop_column("cohort_consistency")
        batch_op.drop_column("assignment_ttl_days")
        batch_op.drop_column("cohort_allocation")
        batch_op.drop_column("cohort_enabled")

    op.drop_table("f_cohort_assignment_ttl", schema=fs)

    # Restore old check constraint
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        op.execute(
            """
            ALTER TABLE father.f_experiment_assignments
            DROP CONSTRAINT IF EXISTS ck_assignment_type;
        """
        )
        op.execute(
            """
            ALTER TABLE father.f_experiment_assignments
            ADD CONSTRAINT ck_assignment_type
            CHECK (assignment_type IN ('bot', 'template', 'user'));
        """
        )
