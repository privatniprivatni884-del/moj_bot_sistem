import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

REVISION = "e2f3a4b5c6d7"  # must match migration revision


def _scaffold(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_cross_bot_kb_entries (
            id INTEGER PRIMARY KEY,
            template VARCHAR(255) NOT NULL,
            question_hash VARCHAR(64) NOT NULL,
            question_text TEXT NOT NULL,
            answer_text TEXT NOT NULL,
            intent VARCHAR(50) NOT NULL,
            language VARCHAR(10) NOT NULL DEFAULT 'sr',
            source_bot_id VARCHAR(255) NOT NULL,
            template_version VARCHAR(50),
            conflict_resolution VARCHAR(50),
            propagated_at DATETIME
        );
        CREATE TABLE bot_registry (
            id INTEGER PRIMARY KEY,
            bot_id VARCHAR(255) NOT NULL,
            token_encrypted TEXT NOT NULL,
            owner_telegram_id BIGINT NOT NULL,
            template VARCHAR(255) NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT 1,
            cross_learning_enabled BOOLEAN NOT NULL DEFAULT 1,
            industry_category VARCHAR(100)
        );
        CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY);
        INSERT INTO alembic_version (version_num) VALUES ('d1e2f3a4b5c6');
    """)
    conn.commit()
    conn.close()


def _alembic_cfg(db_path: str) -> Config:
    cfg = Config("alembic.ini")
    parent = os.path.abspath(os.path.join(__file__, "../../../"))
    cfg.set_main_option("script_location", os.path.join(parent, "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def test_si4_v2_migration_adds_tables_and_columns():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "test.db")
        _scaffold(db_path)
        cfg = _alembic_cfg(db_path)
        command.upgrade(cfg, REVISION)
        eng = create_engine(f"sqlite:///{db_path}")
        insp = inspect(eng)
        expected_tables = {
            "f_cross_bot_quality_gate", "f_cross_bot_review_queue",
            "f_cross_template_bridge", "f_conflict_resolution_training",
            "f_cross_bot_analytics_daily", "f_privacy_control",
            "f_cross_bot_propagation_log", "f_cross_template_bridge_log",
            "f_cross_bot_experiment", "f_cross_bot_rate_limit_state",
            "f_conflict_model_registry", "f_cross_bot_audit_log",
        }
        tables = set(insp.get_table_names())
        assert expected_tables <= tables, expected_tables - tables
        kb_cols = {c["name"] for c in insp.get_columns("f_cross_bot_kb_entries")}
        for col in ("confidence","source_bot_appointments","unique_bots","status",
                    "quality_gate_status","confidence_breakdown","cross_template_source",
                    "ml_resolution_predicted","propagation_active","experiment_id",
                    "source_template_version","target_template_version"):
            assert col in kb_cols, col
        reg_cols = {c["name"] for c in insp.get_columns("bot_registry")}
        for col in ("privacy_kb_propagation","privacy_schedule_mining",
                    "privacy_missing_service","cross_template_enabled","experiment_bucket"):
            assert col in reg_cols, col
