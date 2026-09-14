import os
import sqlite3
import tempfile

from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

REVISION = "f3a4b5c6d7e8"  # must match migration revision


def _scaffold(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_experiments (
            id INTEGER PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            variant_type VARCHAR(20) NOT NULL,
            traffic_allocation JSON NOT NULL DEFAULT '{}',
            holdout_percentage FLOAT NOT NULL DEFAULT 0.05
        );
        CREATE TABLE f_experiment_variants (
            id INTEGER PRIMARY KEY,
            experiment_id INTEGER NOT NULL REFERENCES f_experiments(id),
            name VARCHAR(100) NOT NULL,
            config JSON NOT NULL DEFAULT '{}',
            weight FLOAT NOT NULL DEFAULT 1.0,
            is_control BOOLEAN NOT NULL DEFAULT FALSE
        );
        CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
        INSERT INTO alembic_version (version_num) VALUES ('e2f3a4b5c6d7');
    """)
    conn.commit()
    conn.close()


def _alembic_cfg(db_path: str) -> Config:
    cfg = Config("alembic.ini")
    parent = os.path.abspath(os.path.join(__file__, "../../../"))
    cfg.set_main_option("script_location", os.path.join(parent, "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg


def test_si5_v2_bandit_migration():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "test.db")
        _scaffold(db_path)
        cfg = _alembic_cfg(db_path)
        command.upgrade(cfg, REVISION)
        eng = create_engine(f"sqlite:///{db_path}")
        insp = inspect(eng)
        assert "f_bandit_state" in insp.get_table_names()
        assert "f_bandit_allocation_log" in insp.get_table_names()
        exp_cols = {c["name"] for c in insp.get_columns("f_experiments")}
        for col in ("bandit_enabled", "bandit_type", "bandit_config", "burn_in_pulls", "exploitation_threshold"):
            assert col in exp_cols, col
        var_cols = {c["name"] for c in insp.get_columns("f_experiment_variants")}
        assert "bandit_reward_type" in var_cols
