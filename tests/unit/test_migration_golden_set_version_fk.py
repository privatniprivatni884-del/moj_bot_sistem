"""Tests for golden_set_version_fk migration (M2)."""
import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from alembic import command

REVISION = "20260925_02"
PREV_REVISION = "20260925_01"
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


def _apply_m1(db_path):
    """Apply M1 migration to set up tables with golden_set_version_id columns."""
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    command.upgrade(cfg, "20260925_01")


def test_m2_backfill_and_fk():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)

        # Insert test data with golden_set values
        conn = sqlite3.connect(db_path)
        conn.executescript("""
            INSERT INTO f_optimizer_change_proposals (risk_level, change_type, target, proposed_value, status, golden_set)
            VALUES ('low', 'prompt_tweak', 'test', 'new', 'pending', 'booking_v1');
            INSERT INTO f_proactive_kb_queue (bot_id, question_text, normalized_question, intent, language, occurrence_count, status, confidence, golden_set)
            VALUES ('bot1', 'q', 'q', 'booking', 'sr', 10, 'pending', 0.9, 'booking_v1');
            INSERT INTO f_cross_bot_review_queue (template, question_hash, question_text, answer_text, intent, source_bot_id, confidence, status, golden_set)
            VALUES ('frizer', 'hash1', 'q', 'a', 'booking', 'bot1', 0.9, 'pending', 'booking_v1');
        """)
        conn.commit()
        conn.close()

        # Apply M1
        _apply_m1(db_path)

        # Apply M2
        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
        command.upgrade(cfg, REVISION)

        # Verify backfill
        engine = create_engine(f"sqlite:///{db_path}")
        with engine.connect() as conn:
            for table in ("f_optimizer_change_proposals", "f_proactive_kb_queue", "f_cross_bot_review_queue"):
                result = conn.execute(text(f"SELECT golden_set_version_id FROM {table} WHERE golden_set = 'booking_v1'")).fetchone()
                assert result is not None, f"No version_id backfilled in {table}"
                assert result[0] is not None, f"version_id is NULL in {table}"
                assert result[0] == 1, f"Expected version_id=1 in {table}, got {result[0]}"

            # Verify FK constraints exist (SQLite doesn't enforce but metadata shows)
            insp = inspect(engine)
            for table, fk_name in [
                ("f_optimizer_change_proposals", "fk_optimizer_change_proposals_golden_set_version"),
                ("f_proactive_kb_queue", "fk_proactive_kb_queue_golden_set_version"),
                ("f_cross_bot_review_queue", "fk_cross_bot_review_queue_golden_set_version"),
            ]:
                fks = insp.get_foreign_keys(table)
                # SQLite doesn't return FK names reliably in some versions, just check column has FK
                has_fk = any("golden_set_version_id" in fk["constrained_columns"] for fk in fks)
                assert has_fk, f"FK missing on {table}.golden_set_version_id"


def test_m2_downgrade_drops_fk():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)

        # Apply M1 then M2
        _apply_m1(db_path)
        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
        command.upgrade(cfg, "20260925_02")

        # Downgrade M2
        cfg = Config("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
        command.downgrade(cfg, "20260925_01")

        # Verify FKs dropped (columns remain from M1)
        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)
        for table in ("f_optimizer_change_proposals", "f_proactive_kb_queue", "f_cross_bot_review_queue"):
            fks = insp.get_foreign_keys(table)
            has_fk = any("golden_set_version_id" in fk["constrained_columns"] for fk in fks)
            assert not has_fk, f"FK still present on {table} after downgrade"
        # Columns should still exist (from M1)
        for table in ("f_optimizer_change_proposals", "f_proactive_kb_queue", "f_cross_bot_review_queue"):
            cols = [c["name"] for c in insp.get_columns(table)]
            assert "golden_set_version_id" in cols, f"Column dropped during M2 downgrade on {table}"
