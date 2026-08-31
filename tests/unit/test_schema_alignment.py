from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile

from alembic.command import upgrade
from alembic.config import Config

from src.models.father import Base as FatherBase
from src.models.godfather import Base as GodfatherBase


def _create_child_tables(db: str) -> None:
    """Kreira SAMO child tabele koje migracije NE kreiraju, a referenciraju ih.

    Migracija 14b931c19143 pravi FK na 'appointments' a nijedna migracija je ne
    kreira — child tabele u produkciji kreira runtime create_all u per-bot
    schemаma. Zato _migrated_db() kreira isti podskup kao postojeci fixture
    `_create_child_tables` u tests/unit/test_alembic.py (owners, services,
    employees, appointments, client_history, import_logs). Runtime create_all
    za SVE child tabele se verifikuje posebno u
    test_child_tables_columns_align_with_create_all.
    """
    from tests.unit.test_alembic import _create_child_tables as _create_child_tables_fixture

    _create_child_tables_fixture(db)


def _migrated_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db = f.name
    _create_child_tables(db)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db}")
    upgrade(cfg, "head")
    return db


def _columns(db: str, table: str) -> set[str]:
    conn = sqlite3.connect(db)
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    finally:
        conn.close()


def _models_for(schema: str) -> dict[str, set[str]]:
    metadata = FatherBase.metadata if schema == "father" else GodfatherBase.metadata
    return {
        t.name: {c.name for c in t.columns}
        for t in metadata.tables.values()
        if t.schema == schema
    }


def test_father_model_columns_exist_after_upgrade():
    db = _migrated_db()
    try:
        for table, model_cols in _models_for("father").items():
            db_cols = _columns(db, table)
            missing = model_cols - db_cols
            assert not missing, f"father.{table} fale kolone (drift): {sorted(missing)}"
    finally:
        os.unlink(db)


def test_father_model_has_bot_id_on_ai_cost_log():
    from src.models.father import AiCostLog
    cols = {c.name for c in AiCostLog.__table__.columns}
    assert "bot_id" in cols


def test_godfather_model_columns_exist_after_upgrade():
    db = _migrated_db()
    try:
        for table, model_cols in _models_for("godfather").items():
            db_cols = _columns(db, table)
            missing = model_cols - db_cols
            assert not missing, f"godfather.{table} fale kolone (drift): {sorted(missing)}"
    finally:
        os.unlink(db)


def test_child_tables_columns_align_with_create_all():
    """Child tabele (per-bot, schema=None) moraju imati sve model kolone
    nakon create_all — runtime izvor istine za dinamičke per-bot sheme."""

    from sqlalchemy.ext.asyncio import create_async_engine

    from src.models.child import Base as ChildBase

    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite://")
        child_tables = [t for t in ChildBase.metadata.sorted_tables if t.schema is None]
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync: ChildBase.metadata.create_all(bind=sync, tables=child_tables)
            )

        from sqlalchemy import inspect as sa_inspect

        def _check(conn):
            for name, table in ChildBase.metadata.tables.items():
                if table.schema is not None:
                    continue
                cols = {c["name"] for c in sa_inspect(conn).get_columns(name)}
                assert {c.name for c in table.columns} <= cols, name

        async with engine.connect() as conn:
            await conn.run_sync(_check)
        await engine.dispose()

    asyncio.run(_run())
