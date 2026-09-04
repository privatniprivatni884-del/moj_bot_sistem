from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
import tempfile
import os
import sqlite3


def _create_child_tables(db_path):
    """Create only child tables (schema=None) that migrations may reference via FK."""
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
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE appointments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES owners(id),
            service_id INTEGER NOT NULL REFERENCES services(id),
            employee_id INTEGER REFERENCES employees(id),
            client_telegram_id BIGINT,
            client_name VARCHAR(255) NOT NULL,
            client_phone VARCHAR(50) NOT NULL DEFAULT '',
            appointment_date DATE NOT NULL,
            start_time TIME NOT NULL,
            end_time TIME NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'confirmed',
            cancellation_code VARCHAR(64) UNIQUE NOT NULL,
            location VARCHAR(500) NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            reminder_sent_24h BOOLEAN NOT NULL DEFAULT 0,
            reminder_sent_2h BOOLEAN NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE client_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES owners(id),
            client_telegram_id BIGINT,
            client_name VARCHAR(255) NOT NULL,
            client_phone VARCHAR(50) NOT NULL DEFAULT '',
            total_visits INTEGER NOT NULL DEFAULT 0,
            total_spent FLOAT NOT NULL DEFAULT 0.0,
            first_visit DATETIME,
            last_visit DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE import_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES owners(id),
            filename VARCHAR(500) NOT NULL DEFAULT '',
            format VARCHAR(10) NOT NULL DEFAULT 'csv',
            mode VARCHAR(20) NOT NULL DEFAULT 'merge',
            strict_mode BOOLEAN NOT NULL DEFAULT 1,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            total_rows INTEGER NOT NULL DEFAULT 0,
            imported_employees INTEGER NOT NULL DEFAULT 0,
            imported_schedules INTEGER NOT NULL DEFAULT 0,
            imported_services INTEGER NOT NULL DEFAULT 0,
            imported_employee_ids TEXT NOT NULL DEFAULT '',
            imported_schedule_ids TEXT NOT NULL DEFAULT '',
            error_count INTEGER NOT NULL DEFAULT 0,
            errors_json TEXT NOT NULL DEFAULT '',
            reverted_at DATETIME,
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
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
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


def test_cohort_definition_migration():
    """
    Test the cohort definition migration in isolation.
    
    The full migration chain has pre-existing issues with SQLite (circular dependencies,
    table conflicts from alignment migration). This test stamps the database at the
    revision before the cohort migration (7779407142b1), creates necessary child tables,
    then applies only the cohort migration.
    """
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_child_tables(db_path)
        cfg = _alembic_cfg(db_path)
        
        # Stamp at the revision before cohort migration
        command.stamp(cfg, "7779407142b1")
        
        # Apply only the cohort migration
        command.upgrade(cfg, "001_add_cohort_definition")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        cols = {c["name"] for c in insp.get_columns("f_cohort_definition")}
        expected = {"id", "name", "display_name", "description", "priority", 
                    "is_default", "criteria", "reeval_cron", "reeval_trigger",
                    "assignment_ttl_days", "is_active", "created_at", "updated_at"}
        assert expected <= cols, f"Missing: {expected - cols}"
        
        # Check unique constraint on name (SQLite returns it via get_unique_constraints)
        unique_constraints = insp.get_unique_constraints("f_cohort_definition")
        assert any("name" in uc.get("column_names", []) for uc in unique_constraints), "Unique constraint on name missing"
        
        # Check priority index
        indexes = insp.get_indexes("f_cohort_definition")
        assert any("priority" in idx.get("column_names", []) for idx in indexes), "Priority index missing"
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
