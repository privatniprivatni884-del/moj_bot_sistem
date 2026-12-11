"""add onboarding_complete to owner

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a3b4
Create Date: 2026-08-24

"""
import sqlalchemy as sa
from sqlalchemy import text

from alembic import op

revision = "d9e0f1a2b3c4"
down_revision = "c8d9e0f1a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    schema = None if is_sqlite else "father"
    inspector = sa.inspect(conn)
    
    # Check if column exists
    if schema:
        existing = {c["name"] for c in inspector.get_columns("owners", schema=schema)}
    else:
        existing = {c["name"] for c in inspector.get_columns("owners")}
    
    if "onboarding_complete" not in existing:
        op.add_column(
            "owners",
            sa.Column("onboarding_complete", sa.Boolean(), nullable=False, server_default=sa.false()),
            schema=schema
        )
    
    table_ref = "owners" if is_sqlite else '"father".owners'
    service_ref = "services" if is_sqlite else '"father".services'
    schedule_ref = "schedules" if is_sqlite else '"father".schedules'
    op.execute(text(f"""
        UPDATE {table_ref}
        SET onboarding_complete = TRUE
        WHERE id IN (
            SELECT DISTINCT o.id
            FROM {table_ref} o
            JOIN {service_ref} s ON s.owner_id = o.id
            JOIN {schedule_ref} sch ON sch.owner_id = o.id
        )
    """))


def downgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    schema = None if is_sqlite else "father"
    op.drop_column("owners", "onboarding_complete", schema=schema)
