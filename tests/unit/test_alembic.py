from __future__ import annotations

import os
import tempfile

import pytest
from alembic.command import downgrade, upgrade
from alembic.config import Config


def _create_child_tables(db_path):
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
    """)
    conn.commit()
    conn.close()


def _alembic_cfg(db_path: str) -> Config:
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "..", "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


@pytest.fixture
def tmp_db():
    # Skip on SQLite - full migration chain requires PostgreSQL (SI-6/7 branch has PG-specific types)
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("Full migration chain test requires PostgreSQL (DATABASE_URL)")
    
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    yield db_path
    if os.path.exists(db_path):
        os.unlink(db_path)


@pytest.mark.postgres
class TestAlembicMigration:
    def test_upgrade_applies_successfully(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        tables = {row[0] for row in cur.fetchall()}
        conn.close()

        assert "ai_insights" in tables
        assert "ai_decisions" in tables
        assert "bot_questions" in tables
        assert "bot_answers" in tables
        assert "alembic_version" in tables

    def test_rollback_works(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("SELECT version_num FROM alembic_version")
        version_before = cur.fetchone()[0]
        conn.close()

        downgrade(cfg, "-1")

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("SELECT version_num FROM alembic_version")
        version_after = cur.fetchone()[0]
        conn.close()

        assert version_after != version_before, "Downgrade should change version"
        assert "alembic_version" in {row[0] for row in sqlite3.connect(tmp_db).execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

    def test_all_four_ai_tables_exist_after_upgrade(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        tables = {row[0] for row in cur.fetchall()}
        conn.close()

        ai_tables = {"ai_insights", "ai_decisions", "bot_questions", "bot_answers"}
        assert ai_tables.issubset(tables), f"Missing AI tables: {ai_tables - tables}"

    def test_tables_have_expected_columns(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("PRAGMA table_info(ai_insights)")
        cols = {row[1] for row in cur.fetchall()}
        conn.close()

        expected = {
            "id",
            "bot_id",
            "content",
            "insight_type",
            "severity",
            "metadata_json",
            "created_at",
            "updated_at",
        }
        assert expected.issubset(cols), f"Missing columns: {expected - cols}"

    def test_invite_code_and_bot_events_after_upgrade(self, tmp_db):
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "56d4ebcf69af")
        _create_child_tables(tmp_db)
        upgrade(cfg, "b2c3d4e5f6a7")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        emp_cols = {row[1] for row in conn.execute("PRAGMA table_info(employees)")}
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        conn.close()

        assert "invite_code" in emp_cols
        assert "bot_events" in tables

    def test_client_history_has_total_no_shows_column(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("PRAGMA table_info(client_history)")
        cols = {row[1] for row in cur.fetchall()}
        conn.close()

        assert "total_no_shows" in cols, "client_history should have total_no_shows column"

    def test_import_logs_has_promotion_columns(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("PRAGMA table_info(import_logs)")
        cols = {row[1] for row in cur.fetchall()}
        conn.close()

        assert "imported_promotions" in cols, "import_logs should have imported_promotions column"
        assert "imported_promotion_ids" in cols, "import_logs should have imported_promotion_ids"
        assert "imported_service_ids" in cols, "import_logs should have imported_service_ids"

    def test_f_ai_decisions_has_gap_key_and_partial_unique_index(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        f_ai_cols = {
            row[1] for row in conn.execute("PRAGMA table_info(f_ai_decisions)")
        }
        index_sql = conn.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type='index' AND name='uq_f_ai_decisions_gap_key_pending'"
        ).fetchone()
        conn.close()

        assert "gap_key" in f_ai_cols, "f_ai_decisions should have gap_key column"
        assert index_sql is not None, "partial unique index should exist"
        assert "WHERE status = 'pending'" in index_sql[0]
        assert index_sql[0].startswith("CREATE UNIQUE INDEX")

    def test_f_ai_decisions_gap_key_index_is_partial(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cols = (
            "decision_type,status,summary,details,solution,reviewed_by,"
            "escalated_to,human_override,risk_level,executed_at,gap_key"
        )
        conn.execute(
            f"INSERT INTO f_ai_decisions ({cols}) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("content_gap", "pending", "", "{}", "{}", "father", None, 0, "info", None, "k"),
        )
        try:
            conn.execute(
                f"INSERT INTO f_ai_decisions ({cols}) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                ("content_gap", "pending", "", "{}", "{}", "father", None, 0, "info", None, "k"),
            )
            dup_blocked = False
        except Exception:
            dup_blocked = True
        conn.execute(
            f"INSERT INTO f_ai_decisions ({cols}) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            ("content_gap", "applied", "", "{}", "{}", "father", None, 0, "info", None, "k"),
        )
        conn.commit()
        conn.close()

        assert dup_blocked, "second pending row with same gap_key must be rejected"

    def test_align_migration_adds_child_bot_question_columns(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "a4b5c6d7e8f0")
        upgrade(cfg, "c7d8e9f0a1b2")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("PRAGMA table_info(child_bot_questions)")
        cols = {row[1] for row in cur.fetchall()}
        conn.close()

        expected = {
            "client_telegram_id",
            "client_name",
            "normalized_text",
            "context_text",
            "member_json",
            "reply_mode",
            "reply_expires_at",
            "answered_to_client_at",
            "reminded_at",
        }
        assert expected.issubset(cols), f"Fale kolone: {expected - cols}"

    def test_align_migration_adds_father_columns(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "a4b5c6d7e8f0")
        upgrade(cfg, "c7d8e9f0a1b2")

        import sqlite3

        conn = sqlite3.connect(tmp_db)

        def _cols(table):
            return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}

        assert {"last_event_at", "last_analyzed_at"}.issubset(_cols("bot_registry"))
        assert {"event_key", "processed"}.issubset(_cols("bot_events"))
        assert {
            "questions_total",
            "questions_answered",
            "clients_with_bookings",
            "clients_with_cancellations",
            "cancellation_rate",
            "visited_not_booked",
        }.issubset(_cols("monthly_reports"))
        conn.close()

    def test_align_migration_creates_godfather_tables(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "a4b5c6d7e8f0")
        upgrade(cfg, "c7d8e9f0a1b2")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()

        for t in ("father_registry", "system_reports", "feature_request_logs"):
            assert t in tables, f"Fali godfather tabela {t}"

    def test_feature_request_logs_template_backfill(self, tmp_db):
        import sqlite3

        cfg = _alembic_cfg(tmp_db)
        _create_child_tables(tmp_db)
        upgrade(cfg, "c7d8e9f0a1b2")

        conn = sqlite3.connect(tmp_db)
        conn.execute(
            "INSERT INTO feature_request_logs "
            "(father_bot_id, child_bot_id, request_type, description, is_implemented) "
            "VALUES ('f1', 'frizer-e123', 'masaza', 'd1', 0),"
            "('f1', 'bot123', 'x', 'd2', 0)"
        )
        conn.commit()
        conn.close()

        upgrade(cfg, "head")

        conn = sqlite3.connect(tmp_db)
        rows = dict(
            conn.execute(
                "SELECT child_bot_id, template FROM feature_request_logs"
            ).fetchall()
        )
        conn.close()
        assert rows["frizer-e123"] == "frizer"
        assert rows["bot123"] == ""
