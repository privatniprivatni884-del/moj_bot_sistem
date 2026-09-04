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


def _create_father_tables(db_path):
    """Create father schema tables needed for the cohort extensions migration."""
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_experiments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name VARCHAR(255) NOT NULL,
            description TEXT DEFAULT '',
            template VARCHAR(255),
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            variant_type VARCHAR(20) NOT NULL,
            traffic_allocation JSON NOT NULL DEFAULT '{}',
            holdout_percentage FLOAT NOT NULL DEFAULT 0.05,
            ramp_config JSON,
            guardrail_config JSON,
            sequential_config JSON,
            winner_variant_id INTEGER,
            concluded_at DATETIME,
            bandit_enabled BOOLEAN NOT NULL DEFAULT 0,
            bandit_type VARCHAR(20),
            bandit_config JSON,
            bandit_reward_type VARCHAR(50),
            burn_in_pulls INTEGER NOT NULL DEFAULT 10,
            exploitation_threshold FLOAT NOT NULL DEFAULT 0.95,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE f_experiment_variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            name VARCHAR(100) NOT NULL,
            config JSON NOT NULL DEFAULT '{}',
            weight FLOAT NOT NULL DEFAULT 1.0,
            is_control BOOLEAN NOT NULL DEFAULT 0,
            bandit_reward_type VARCHAR(50),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            UNIQUE(experiment_id, name)
        );
        CREATE TABLE f_experiment_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            assignment_type VARCHAR(20) NOT NULL,
            assignment_key VARCHAR(255) NOT NULL,
            assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            UNIQUE(experiment_id, assignment_type, assignment_key)
        );
        CREATE TABLE f_experiment_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            event_type VARCHAR(50) NOT NULL,
            assignment_key VARCHAR(255),
            payload JSON,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE f_experiment_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            window_days INTEGER NOT NULL,
            sample_size INTEGER NOT NULL DEFAULT 0,
            question_reduction_rate FLOAT,
            p_value FLOAT,
            outcome_status VARCHAR(20),
            cost_per_interaction FLOAT,
            tokens_per_interaction FLOAT,
            success_rate FLOAT,
            computed_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            UNIQUE(experiment_id, variant_id, window_days)
        );
        CREATE TABLE f_bandit_state (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            alpha FLOAT NOT NULL DEFAULT 1.0,
            beta FLOAT NOT NULL DEFAULT 1.0,
            pulls INTEGER NOT NULL DEFAULT 0,
            rewards FLOAT NOT NULL DEFAULT 0.0,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            UNIQUE(experiment_id, variant_id)
        );
        CREATE TABLE f_bandit_allocation_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id INTEGER NOT NULL,
            variant_id INTEGER NOT NULL,
            allocation_probability FLOAT NOT NULL,
            method VARCHAR(50) NOT NULL,
            context JSON,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
        CREATE TABLE f_ai_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            decision_type VARCHAR(50) NOT NULL,
            status VARCHAR(20) DEFAULT 'pending',
            summary TEXT DEFAULT '',
            details TEXT DEFAULT '{}',
            solution TEXT DEFAULT '{}',
            reviewed_by VARCHAR(50) DEFAULT 'father',
            escalated_to VARCHAR(50),
            human_override BOOLEAN DEFAULT 0,
            risk_level VARCHAR(20) DEFAULT 'info',
            gap_key VARCHAR(255),
            executed_at DATETIME,
            outcome_status VARCHAR(20) DEFAULT 'pending',
            first_measured_at DATETIME,
            last_measured_at DATETIME,
            outcome_summary TEXT DEFAULT '{}',
            rollback_info TEXT,
            experiment_id INTEGER,
            experiment_variant_id INTEGER
        );
        CREATE TABLE f_ai_cost_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_role VARCHAR(100),
            model VARCHAR(100),
            input_tokens INTEGER DEFAULT 0,
            output_tokens INTEGER DEFAULT 0,
            cost FLOAT DEFAULT 0.0,
            duration_ms INTEGER DEFAULT 0,
            success BOOLEAN DEFAULT 1,
            error_message TEXT,
            experiment_id INTEGER,
            experiment_variant_id INTEGER,
            bot_id VARCHAR(255)
        );
        CREATE TABLE f_ai_insights (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bot_id VARCHAR(255) NOT NULL,
            insight_type VARCHAR(50) NOT NULL,
            severity VARCHAR(20) DEFAULT 'info',
            title VARCHAR(255) DEFAULT '',
            message TEXT DEFAULT '',
            action_required BOOLEAN DEFAULT 0,
            dismissed_at DATETIME
        );
        CREATE TABLE f_ai_decision_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            decision_id INTEGER NOT NULL,
            event_type VARCHAR(50) NOT NULL,
            previous_status VARCHAR(20),
            new_status VARCHAR(20) NOT NULL,
            actor VARCHAR(50) NOT NULL,
            notes TEXT
        );
    """)
    conn.commit()
    conn.close()


def _alembic_cfg(db_path: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def test_cohort_extensions_migration():
    """
    Test the cohort extensions migration in isolation.
    
    Creates necessary child and father tables, stamps at 004_add_cohort_health,
    then applies only the 005 cohort extensions migration.
    """
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        _create_child_tables(db_path)
        _create_father_tables(db_path)
        cfg = _alembic_cfg(db_path)
        
        # Stamp at the revision before cohort extensions migration
        command.stamp(cfg, "004_add_cohort_health")
        
        # Apply only the cohort extensions migration
        command.upgrade(cfg, "005_add_cohort_extensions")

        engine = create_engine(f"sqlite:///{db_path}")
        insp = inspect(engine)

        # Check f_cohort_assignment_ttl
        cols = {c["name"] for c in insp.get_columns("f_cohort_assignment_ttl")}
        expected_ttl = {"experiment_id", "cohort_name", "ttl_days", "reeval_on_expiry"}
        assert expected_ttl <= {c["name"] for c in insp.get_columns("f_cohort_assignment_ttl")}

        # Check f_experiment new columns
        exp_cols = {c["name"] for c in insp.get_columns("f_experiments")}
        for col in ("cohort_enabled", "cohort_allocation", "assignment_ttl_days", "cohort_consistency"):
            assert col in exp_cols, f"Missing Experiment column: {col}"

        # Check assignment_type can be "cohort" (check constraint)
        # This is harder to test in SQLite; we'll verify in model test instead
    finally:
        if os.path.exists(db_path):
            os.unlink(db_path)
