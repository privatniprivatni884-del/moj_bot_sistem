import os
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command


def _create_base_tables(db_path):
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE owners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_id BIGINT UNIQUE NOT NULL,
            name VARCHAR(255) NOT NULL,
            phone VARCHAR(50) NOT NULL DEFAULT '',
            email VARCHAR(255) NOT NULL DEFAULT '',
            business_name VARCHAR(255) NOT NULL DEFAULT '',
            timezone VARCHAR(50) NOT NULL DEFAULT 'Europe/Belgrade',
            language VARCHAR(10) NOT NULL DEFAULT 'sr',
            is_active BOOLEAN NOT NULL DEFAULT 1,
            accepts_online_payment BOOLEAN NOT NULL DEFAULT 0,
            is_worker BOOLEAN NOT NULL DEFAULT 0,
            onboarding_complete BOOLEAN NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE services (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES owners(id),
            name VARCHAR(255) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            duration_minutes INTEGER NOT NULL,
            price FLOAT NOT NULL,
            currency VARCHAR(10) NOT NULL DEFAULT 'EUR',
            is_active BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES owners(id),
            telegram_id BIGINT,
            name VARCHAR(255) NOT NULL,
            phone VARCHAR(50) NOT NULL DEFAULT '',
            is_active BOOLEAN NOT NULL DEFAULT 1,
            invite_code VARCHAR(64) UNIQUE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE knowledge_base (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES owners(id),
            question TEXT NOT NULL,
            answer TEXT NOT NULL DEFAULT '',
            keywords TEXT NOT NULL DEFAULT '',
            usage_count INTEGER NOT NULL DEFAULT 0,
            answered BOOLEAN NOT NULL DEFAULT 0,
            proactive_source BOOLEAN NOT NULL DEFAULT 0,
            cross_bot_source BOOLEAN NOT NULL DEFAULT 0,
            source_template VARCHAR(255),
            source_bot_id VARCHAR(255),
            template_version VARCHAR(50),
            template VARCHAR(255),
            confidence FLOAT,
            last_verified_at DATETIME,
            valid_until DATETIME,
            source_question_id INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE f_proactive_kb_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bot_id VARCHAR(255) NOT NULL,
            question_text TEXT NOT NULL,
            normalized_question TEXT NOT NULL,
            intent VARCHAR(50) NOT NULL,
            language VARCHAR(10) NOT NULL DEFAULT 'sr',
            occurrence_count INTEGER NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            next_retry_at DATETIME,
            retry_count INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            processed_at DATETIME,
            template VARCHAR(255),
            confidence FLOAT,
            generated_answer TEXT,
            reviewed_by VARCHAR(50),
            reviewed_at DATETIME,
            golden_set VARCHAR(100),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            UNIQUE(bot_id, normalized_question, intent, language)
        );
        CREATE TABLE bot_registry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bot_id VARCHAR(255) UNIQUE NOT NULL,
            token_encrypted VARCHAR(255) NOT NULL,
            owner_telegram_id BIGINT NOT NULL,
            template VARCHAR(255) NOT NULL DEFAULT '',
            status VARCHAR(20) NOT NULL DEFAULT 'active',
            last_report_at DATETIME,
            last_event_at DATETIME,
            last_analyzed_at DATETIME,
            is_active BOOLEAN NOT NULL DEFAULT 1,
            cross_learning_enabled BOOLEAN NOT NULL DEFAULT 1,
            industry_category VARCHAR(100),
            language_preference VARCHAR(10),
            privacy_kb_propagation BOOLEAN NOT NULL DEFAULT 1,
            privacy_schedule_mining BOOLEAN NOT NULL DEFAULT 1,
            privacy_missing_service BOOLEAN NOT NULL DEFAULT 1,
            cross_template_enabled BOOLEAN NOT NULL DEFAULT 0,
            experiment_bucket VARCHAR(20),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE f_proactive_kb_config (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bot_id VARCHAR(255) NOT NULL UNIQUE,
            config TEXT NOT NULL DEFAULT '{}',
            enabled BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
    """)
    conn.commit()
    conn.close()


def _alembic_cfg(db_path: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def _stamp_head(db_path: str) -> None:
    """Stamp the alembic version to the current head (9200748ae5b0) without running migrations."""
    import sqlite3
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL)")
    conn.execute("INSERT OR REPLACE INTO alembic_version (version_num) VALUES (?)", ("9200748ae5b0",))
    conn.commit()
    conn.close()


def test_migration_has_quality_columns():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_base_tables(db_path)
        _stamp_head(db_path)
        cfg = _alembic_cfg(db_path)
        command.upgrade(cfg, "head")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        f_cols = {c["name"] for c in insp.get_columns("f_proactive_kb_queue")}
        assert {"template", "language", "confidence", "generated_answer", "reviewed_by", "reviewed_at",
                "quality_gate_result", "quality_gate_score", "confidence_dims", "calibrated_confidence",
                "review_assignee_id", "review_sla_due", "review_started_at", "review_completed_at",
                "review_decision", "review_diff"} <= f_cols

        kb_cols = {c["name"] for c in insp.get_columns("knowledge_base")}
        assert {"quality_gate_result", "quality_gate_score", "calibrated_confidence"} <= kb_cols

        bot_registry_cols = {c["name"] for c in insp.get_columns("bot_registry")}
        assert "reviewer_config" in bot_registry_cols

        # New tables
        tables = insp.get_table_names()
        assert "kb_review_audit" in tables
        assert "kb_quality_gate_log" in tables
        assert "kb_review_config" in tables
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
