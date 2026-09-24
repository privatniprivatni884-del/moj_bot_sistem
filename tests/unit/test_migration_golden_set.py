"""Tests for golden_set columns migration."""
import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

REVISION = "20260924_120000"
CURRENT_HEAD = "20260922_120001"


def _scaffold(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_optimizer_change_proposals (
            id INTEGER PRIMARY KEY, risk_level VARCHAR(20), change_type VARCHAR(30),
            target VARCHAR(150), proposed_value TEXT, status VARCHAR(20)
        );
        CREATE TABLE f_proactive_kb_queue (
            id INTEGER PRIMARY KEY, bot_id VARCHAR(255), question_text TEXT,
            normalized_question TEXT, intent VARCHAR(50), language VARCHAR(10),
            occurrence_count INTEGER, status VARCHAR(20), confidence REAL
        );
        CREATE TABLE f_cross_bot_review_queue (
            id INTEGER PRIMARY KEY, template VARCHAR(255), question_hash VARCHAR(64),
            question_text TEXT, answer_text TEXT, intent VARCHAR(50),
            source_bot_id VARCHAR(255), confidence REAL, status VARCHAR(20)
        );
        CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
        INSERT INTO alembic_version (version_num) VALUES ('%s');
    """ % CURRENT_HEAD)
    conn.commit()
    conn.close()


def _cfg(db_path):
    cfg = Config("alembic.ini")
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "../../alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def test_migration_upgrade_adds_golden_set_columns():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)
        command.upgrade(_cfg(db_path), REVISION)
        insp = inspect(create_engine(f"sqlite:///{db_path}"))

        for table in ("f_optimizer_change_proposals", "f_proactive_kb_queue", "f_cross_bot_review_queue"):
            cols = [c["name"] for c in insp.get_columns(table)]
            assert "golden_set" in cols, f"golden_set missing in {table}"


def test_migration_downgrade_drops_golden_set_columns():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)
        command.upgrade(_cfg(db_path), REVISION)
        command.downgrade(_cfg(db_path), CURRENT_HEAD)
        insp = inspect(create_engine(f"sqlite:///{db_path}"))

        for table in ("f_optimizer_change_proposals", "f_proactive_kb_queue", "f_cross_bot_review_queue"):
            cols = [c["name"] for c in insp.get_columns(table)]
            assert "golden_set" not in cols, f"golden_set still present in {table} after downgrade"
