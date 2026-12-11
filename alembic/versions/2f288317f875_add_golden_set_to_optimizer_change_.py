"""add golden_set to optimizer_change_proposals

Revision ID: 2f288317f875
Revises: 20260912_084732
Create Date: 2026-09-12 23:54:09.967733

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = '2f288317f875'
down_revision: Union[str, Sequence[str], None] = '20260912_084732'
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
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    
    schema = None if is_sqlite else FATHER_SCHEMA
    
    # Check if table exists and column exists using raw SQL
    if is_sqlite:
        print("DEBUG: Running synchronous SQLite connection for 2f288317f875")
        # Use synchronous SQLite connection to avoid aiosqlite thread issues
        import sqlite3
        db_path = conn.engine.url.database
        if db_path.startswith("sqlite:///"):
            db_path = db_path[10:]  # Remove "sqlite:///"
        elif db_path.startswith("sqlite+aiosqlite:///"):
            db_path = db_path[18:]  # Remove "sqlite+aiosqlite:///"
        
        print(f"DEBUG: Database path: {db_path}")
        sync_conn = sqlite3.connect(db_path)
        try:
            # Check if table exists
            cursor = sync_conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='f_optimizer_change_proposals'")
            if not cursor.fetchone():
                print("DEBUG: Table f_optimizer_change_proposals does not exist")
                return
            
            # Check if column exists
            cursor = sync_conn.execute("PRAGMA table_info(f_optimizer_change_proposals)")
            columns = {row[1] for row in cursor.fetchall()}
            print(f"DEBUG: Columns in f_optimizer_change_proposals: {columns}")
            if "golden_set" in columns:
                print("DEBUG: golden_set already exists, skipping")
                return
            
            # Add column
            print("DEBUG: Adding golden_set column via synchronous connection")
            sync_conn.execute('ALTER TABLE f_optimizer_change_proposals ADD COLUMN golden_set VARCHAR(100)')
            sync_conn.commit()
            print("DEBUG: Successfully added golden_set column")
        except Exception as e:
            print(f"DEBUG: Error in synchronous connection: {e}")
            if "duplicate column name" in str(e).lower():
                print("DEBUG: Column already exists (caught)")
                return
            raise
        finally:
            sync_conn.close()
    else:
        inspector = sa.inspect(conn)
        if "f_optimizer_change_proposals" not in inspector.get_table_names(schema=schema):
            return
        existing = {c["name"] for c in inspector.get_columns("f_optimizer_change_proposals", schema=schema)}
        if "golden_set" not in existing:
            with op.batch_alter_table("f_optimizer_change_proposals", schema=FATHER_SCHEMA) as batch_op:
                batch_op.add_column(sa.Column("golden_set", sa.String(100), nullable=True))


def downgrade() -> None:
    _schema_arg()
    with op.batch_alter_table("f_optimizer_change_proposals", schema=FATHER_SCHEMA if not _is_sqlite() else None) as batch_op:
        batch_op.drop_column("golden_set")

