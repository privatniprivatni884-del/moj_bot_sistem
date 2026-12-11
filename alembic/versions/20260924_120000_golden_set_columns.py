"""Add golden_set columns to optimizer_change_proposals, proactive_kb_queue, cross_bot_review_queue

Revision ID: 20260924_120000
Revises: 20260922_120001
Create Date: 2026-09-24
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "20260924_120000"
down_revision: Union[str, Sequence[str], None] = "20260922_120001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _schema_arg() -> dict:
    if _is_sqlite():
        return {}
    return {"schema": FATHER_SCHEMA}


def _column_exists_sqlite(conn, table: str, column: str) -> bool:
    """Check if column exists in SQLite table."""
    cursor = conn.execute(f"PRAGMA table_info({table})")
    columns = {row[1] for row in cursor.fetchall()}
    return column in columns


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    
    if is_sqlite:
        # Use synchronous connection for reliable ALTER TABLE
        import sqlite3
        db_path = conn.engine.url.database
        if db_path.startswith("sqlite:///"):
            db_path = db_path[10:]
        elif db_path.startswith("sqlite+aiosqlite:///"):
            db_path = db_path[18:]
        
        sync_conn = sqlite3.connect(db_path)
        try:
            # f_optimizer_change_proposals
            if _column_exists_sqlite(sync_conn, "f_optimizer_change_proposals", "golden_set"):
                print("DEBUG: golden_set already exists in f_optimizer_change_proposals")
            else:
                sync_conn.execute('ALTER TABLE f_optimizer_change_proposals ADD COLUMN golden_set VARCHAR(100)')
                print("DEBUG: Added golden_set to f_optimizer_change_proposals")
            
            # f_proactive_kb_queue
            if _column_exists_sqlite(sync_conn, "f_proactive_kb_queue", "golden_set"):
                print("DEBUG: golden_set already exists in f_proactive_kb_queue")
            else:
                sync_conn.execute('ALTER TABLE f_proactive_kb_queue ADD COLUMN golden_set VARCHAR(100)')
                print("DEBUG: Added golden_set to f_proactive_kb_queue")
            
            # f_cross_bot_review_queue
            if _column_exists_sqlite(sync_conn, "f_cross_bot_review_queue", "golden_set"):
                print("DEBUG: golden_set already exists in f_cross_bot_review_queue")
            else:
                sync_conn.execute('ALTER TABLE f_cross_bot_review_queue ADD COLUMN golden_set VARCHAR(100)')
                print("DEBUG: Added golden_set to f_cross_bot_review_queue")
            
            sync_conn.commit()
        finally:
            sync_conn.close()
    else:
        # PostgreSQL - use batch_alter_table with column existence check
        inspector = sa.inspect(conn)
        schema = "father"
        
        # f_optimizer_change_proposals
        if "f_optimizer_change_proposals" in inspector.get_table_names(schema=schema):
            existing = {c["name"] for c in inspector.get_columns("f_optimizer_change_proposals", schema=schema)}
            if "golden_set" not in existing:
                with op.batch_alter_table("f_optimizer_change_proposals", schema=schema) as batch_op:
                    batch_op.add_column(sa.Column("golden_set", sa.String(100), nullable=True))
        
        # f_proactive_kb_queue
        if "f_proactive_kb_queue" in inspector.get_table_names(schema=schema):
            existing = {c["name"] for c in inspector.get_columns("f_proactive_kb_queue", schema=schema)}
            if "golden_set" not in existing:
                with op.batch_alter_table("f_proactive_kb_queue", schema=schema) as batch_op:
                    batch_op.add_column(sa.Column("golden_set", sa.String(100), nullable=True))
        
        # f_cross_bot_review_queue
        if "f_cross_bot_review_queue" in inspector.get_table_names(schema=schema):
            existing = {c["name"] for c in inspector.get_columns("f_cross_bot_review_queue", schema=schema)}
            if "golden_set" not in existing:
                with op.batch_alter_table("f_cross_bot_review_queue", schema=schema) as batch_op:
                    batch_op.add_column(sa.Column("golden_set", sa.String(100), nullable=True))


def downgrade() -> None:
# schema_arg = _schema_arg()  # unused with raw ALTER TABLE

    # Drop golden_set column from f_optimizer_change_proposals
    op.execute(
        sa.text(
            'ALTER TABLE f_optimizer_change_proposals DROP COLUMN golden_set'
        ).execution_options(autocommit=True)
    )

    # Drop golden_set column from f_proactive_kb_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_proactive_kb_queue DROP COLUMN golden_set'
        ).execution_options(autocommit=True)
    )

    # Drop golden_set column from f_cross_bot_review_queue
    op.execute(
        sa.text(
            'ALTER TABLE f_cross_bot_review_queue DROP COLUMN golden_set'
        ).execution_options(autocommit=True)
    )
