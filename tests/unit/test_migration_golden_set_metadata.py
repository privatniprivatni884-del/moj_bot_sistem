"""Tests for golden_set_metadata migration (M1)."""
import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

REVISION = "20260925_01"
CURRENT_HEAD = "20260924_120000"


def _scaffold(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_optimizer_change_proposals (
            id INTEGER PRIMARY KEY, risk_level VARCHAR(20), change_type VARCHAR(30),
            target VARCHAR(150), proposed_value TEXT, status VARCHAR(20), golden_set VARCHAR(100)
        );
        CREATE TABLE f_proactive_kb_queue (
            id INTEGER PRIMARY KEY, bot_id VARCHAR(255), question_text TEXT,
            normalized_question TEXT, intent VARCHAR(50), language VARCHAR(10),
            occurrence_count INTEGER, status VARCHAR(20), confidence REAL, golden_set VARCHAR(100)
        );
        CREATE TABLE f_cross_bot_review_queue (
            id INTEGER PRIMARY KEY, template VARCHAR(255), question_hash VARCHAR(64),
            question_text TEXT, answer_text TEXT, intent VARCHAR(50),
            source_bot_id VARCHAR(255), confidence REAL, status VARCHAR(20), golden_set VARCHAR(100)
        );
        CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
        INSERT INTO alembic_version (version_num) VALUES ('%s');
    """ % CURRENT_HEAD)
    conn.commit()
    conn.close()


def _cfg(db_path):
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def test_m1_upgrade_creates_table_and_columns():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)
        command.upgrade(_cfg(db_path), REVISION)
        insp = inspect(create_engine(f"sqlite:///{db_path}"))

        # Check table exists
        assert "f_golden_set_metadata" in insp.get_table_names()

        # Check columns in metadata table
        cols = [c["name"] for c in insp.get_columns("f_golden_set_metadata")]
        expected = ["id", "name", "version", "description", "tags", "author", "is_active", "deprecated_at", "created_at", "updated_at"]
        for c in expected:
            assert c in cols, f"missing column: {c}"

        # Check unique constraint
        uniques = insp.get_unique_constraints("f_golden_set_metadata")
        assert any("name" in u["column_names"] and "version" in u["column_names"] for u in uniques)

        # Check 3 columns added to existing tables
        for table in ("f_optimizer_change_proposals", "f_proactive_kb_queue", "f_cross_bot_review_queue"):
            cols = [c["name"] for c in insp.get_columns(table)]
            assert "golden_set_version_id" in cols, f"golden_set_version_id missing in {table}"

        # Check seed row exists
        from sqlalchemy import text
        engine = create_engine(f"sqlite:///{db_path}")
        with engine.connect() as conn:
            result = conn.execute(text("SELECT name, version, author, is_active FROM f_golden_set_metadata")).fetchone()
            assert result is not None
            assert result[0] == "booking_v1"
            assert result[1] == "1.0.0"
            assert result[2] == "system"
            assert result[3] == 1


def test_m1_downgrade_drops_table_and_columns():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)
        command.upgrade(_cfg(db_path), REVISION)
        command.downgrade(_cfg(db_path), CURRENT_HEAD)
        insp = inspect(create_engine(f"sqlite:///{db_path}"))

        assert "f_golden_set_metadata" not in insp.get_table_names()

        for table in ("f_optimizer_change_proposals", "f_proactive_kb_queue", "f_cross_bot_review_queue"):
            cols = [c["name"] for c in insp.get_columns(table)]
            assert "golden_set_version_id" not in cols, f"golden_set_version_id still in {table}"
