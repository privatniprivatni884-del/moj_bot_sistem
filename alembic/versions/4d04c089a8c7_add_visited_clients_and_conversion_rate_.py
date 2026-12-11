"""add visited_clients and conversion_rate to monthly_reports

Revision ID: 4d04c089a8c7
Revises: 20260925_02
Create Date: 2026-09-24 22:28:11.816268

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '4d04c089a8c7'
down_revision: Union[str, Sequence[str], None] = '20260925_02'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    inspector = sa.inspect(conn)
    
    schema = None if is_sqlite else "father"
    
    # Check if table exists
    if schema:
        if "monthly_reports" not in inspector.get_table_names(schema=schema):
            return
    else:
        if "monthly_reports" not in inspector.get_table_names():
            return
    
    if is_sqlite:
        # Use synchronous connection
        import sqlite3
        db_path = conn.engine.url.database
        if db_path.startswith("sqlite:///"):
            db_path = db_path[10:]
        elif db_path.startswith("sqlite+aiosqlite:///"):
            db_path = db_path[18:]
        
        sync_conn = sqlite3.connect(db_path)
        try:
            cursor = sync_conn.execute("PRAGMA table_info(monthly_reports)")
            columns = {row[1] for row in cursor.fetchall()}
            if "visited_clients" not in columns:
                sync_conn.execute('ALTER TABLE monthly_reports ADD COLUMN visited_clients INTEGER DEFAULT 0 NOT NULL')
            if "conversion_rate" not in columns:
                sync_conn.execute('ALTER TABLE monthly_reports ADD COLUMN conversion_rate FLOAT')
            sync_conn.commit()
        finally:
            sync_conn.close()
    else:
        existing = {c["name"] for c in inspector.get_columns("monthly_reports", schema=schema)}
        if "visited_clients" not in existing:
            op.add_column(
                "monthly_reports",
                sa.Column("visited_clients", sa.Integer(), nullable=False, server_default="0"),
                schema=schema,
            )
        if "conversion_rate" not in existing:
            op.add_column(
                "monthly_reports",
                sa.Column("conversion_rate", sa.Float(), nullable=True),
                schema=schema,
            )


def downgrade() -> None:
    op.drop_column("monthly_reports", "conversion_rate", schema="father")
    op.drop_column("monthly_reports", "visited_clients", schema="father")
