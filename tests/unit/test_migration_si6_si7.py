import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

REVISION = "7779407142b1"
CURRENT_HEAD = "f5c6d7e8f9a0"

def _scaffold(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_experiments (
            id INTEGER PRIMARY KEY, name VARCHAR(255) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            variant_type VARCHAR(20) NOT NULL,
            traffic_allocation JSON NOT NULL DEFAULT '{}',
            holdout_percentage FLOAT NOT NULL DEFAULT 0.05
        );
        CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
        INSERT INTO alembic_version (version_num) VALUES ('%s');
    """ % CURRENT_HEAD)
    conn.commit()
    conn.close()

def _cfg(db_path):
    cfg = Config("alembic.ini")
    parent = os.path.abspath(os.path.join(__file__, "../../../"))
    cfg.set_main_option("script_location", os.path.join(parent, "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg

def test_si6_si7_migration():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "t.db")
        _scaffold(db_path)
        command.upgrade(_cfg(db_path), REVISION)
        insp = inspect(create_engine(f"sqlite:///{db_path}"))
        for t in ("f_prompt_versions", "f_optimizer_config", "f_optimizer_change_proposals", "f_model_registry"):
            assert t in insp.get_table_names(), t
