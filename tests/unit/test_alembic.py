from __future__ import annotations

import os
import tempfile

import pytest
from alembic.command import downgrade, upgrade
from alembic.config import Config


def _alembic_cfg(db_path: str) -> Config:
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "..", "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


@pytest.fixture
def tmp_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    yield db_path
    if os.path.exists(db_path):
        os.unlink(db_path)


class TestAlembicMigration:
    def test_upgrade_applies_successfully(self, tmp_db):
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = {row[0] for row in cur.fetchall()}
        conn.close()

        assert "ai_insights" in tables
        assert "ai_decisions" in tables
        assert "bot_questions" in tables
        assert "bot_answers" in tables
        assert "alembic_version" in tables

    def test_rollback_works(self, tmp_db):
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        conn.close()

        downgrade(cfg, "-1")

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        after = {row[0] for row in cur.fetchall()}
        conn.close()

        assert "ai_insights" not in after
        assert "ai_decisions" not in after
        assert "bot_questions" not in after
        assert "bot_answers" not in after
        assert "alembic_version" in after

        new_tables = after - {"alembic_version"}
        assert len(new_tables) == 0, f"Unexpected tables remain: {new_tables}"

    def test_all_four_ai_tables_exist_after_upgrade(self, tmp_db):
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = {row[0] for row in cur.fetchall()}
        conn.close()

        ai_tables = {"ai_insights", "ai_decisions", "bot_questions", "bot_answers"}
        assert ai_tables.issubset(tables), f"Missing AI tables: {ai_tables - tables}"

    def test_tables_have_expected_columns(self, tmp_db):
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
