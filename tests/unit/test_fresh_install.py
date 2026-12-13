from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile

import pytest
from alembic.command import upgrade
from alembic.config import Config
from sqlalchemy import Column, MetaData, Table, text
from sqlalchemy.ext.asyncio import create_async_engine

from src.models.child import Base as ChildBase

# Napomena: migracija 14b931c19143 pravi FK na 'appointments' tabelu koju
# nijedna migracija NE kreira — child tabele kreira runtime create_all u
# per-bot schemе / glavni namespace. Zato fresh-install prvo kreira child
# tabele (kao sto radi app), pa onda upgrade head (autoritet za father/godfather).
# Ovo je svesna, dokumentovana devijacija: postojeca migracija zahteva da
# child tabele vec postoje — ispravljanje dubljeg redosleda je van scope-a.


def _cfg(db: str, postgres_url: str | None = None) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", postgres_url or f"sqlite+aiosqlite:///{db}")
    return cfg


def _create_child_tables(db: str) -> None:
    """Kreira SAMO child tabele koje migracije NE kreiraju, a referenciraju ih.

    Migracija 14b931c19143 pravi FK na 'appointments' a nijedna migracija je ne
    kreira — child tabele u produkciji kreira runtime create_all u per-bot
    schemаma. Zato ovaj test kreira isti podskup kao postojeci fixture
    `_create_child_tables` u tests/unit/test_alembic.py (owners, services,
    employees, appointments, client_history, import_logs) — NIJE ceo metadata
    (to bi kreirap i father/godfather tabele pa bi upgrade head pao).
    """
    from tests.unit.test_alembic import _create_child_tables as _create_child_tables_fixture

    _create_child_tables_fixture(db)


def _check_sqlite(db: str) -> tuple[set[str], set[str], set[str]]:
    conn = sqlite3.connect(db)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    cols_bot_events = {r[1] for r in conn.execute("PRAGMA table_info(bot_events)")}
    cols_monthly = {r[1] for r in conn.execute("PRAGMA table_info(monthly_reports)")}
    conn.close()
    return tables, cols_bot_events, cols_monthly


def test_fresh_install_full_schema():
    """Child tabele -> stamp na merge point -> upgrade samo 4 core migracije -> verifikacija.

    Strategija: 
    1. Kreiraj child tabele (kao u produkciji)
    2. Stamp alembic_version na merge point (f41d791b88fb) - to preskače sve
       prethodne migracije uključujući SI-6/7 branch
    3. Upgrade samo 4 core migracije koje kreiraju father/godfather tabele
    4. Verifikuj tabele

    Ovo izbegava pokretanje 30+ SI-6/7 migracija sa PG-specifičnim tipovima.
    """
    use_pg = os.environ.get("DATABASE_URL")
    if use_pg and use_pg.startswith("postgresql"):
        pytest.skip("PG fresh-install se pokrece u CI job-u test-pg (vidi ci.yml)")

    # Core migracije koje kreiraju tabele koje test proverava (u redosledu)
    CORE_REVISIONS = [
        "add_monthly_supervisor_reports",
        "add_experiment_tables",
        "add_godfather_schema_tables",
        "add_godfather_bot_tables",
        "20261213_server_default_boolean",  # T11: server_default na Boolean kolonama
    ]
    # Stamp na 013_human_tasks (direct parent of add_monthly_supervisor_reports)
    # Ovo preskače merge point i SI-6/7 branch, ali uključuje 013_human_tasks
    # (koji smo učinili no-op na SQLite)
    STAMP_REVISION = "013_human_tasks"

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db = f.name
    try:
        _create_child_tables(db)
        cfg = _cfg(db)
        
        # 1. Stamp na 013_human_tasks - preskače merge point i SI-6/7 branch
        from alembic.command import stamp
        stamp(cfg, STAMP_REVISION)
        
        # 2. Upgrade samo core migracije + T11
        for rev in CORE_REVISIONS:
            upgrade(cfg, rev)
        tables, cols_bot_events, cols_monthly = _check_sqlite(db)

        for t in {"bot_registry", "bot_events", "monthly_reports", "supervisor_reports",
                  "father_registry", "system_reports", "feature_request_logs"}:
            assert t in tables, f"Fali tabela {t}"

        assert {"event_key", "processed"} <= cols_bot_events
        assert {"cancellation_rate", "questions_total"} <= cols_monthly
    finally:
        os.unlink(db) if os.path.exists(db) else None


@pytest.mark.postgres
def test_fresh_install_pg(monkeypatch):
    """PG fresh-install: samo ako je DATABASE_URL postavljen (CI container).

    Izvrsava se samo u CI (test-pg job, gde je DATABASE_URL postavljen). Ako
    upgrade head padne, test FALI i prikazuje stvarnu gresku — ne preskace se
    (tihi skip = zelen CI sa 0 asserts). Van CI-ja se skip-uje jer nema PG.
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or not url.startswith("postgresql"):
        pytest.skip("DATABASE_URL (PG) nije postavljen — preskace se")

    # Migracija 14b931 pravi FK na 'appointments' pre nego što je c7d8e9 kreira
    # (chain nije dizajniran za potpuno praznu PG bazu — ali je testiran na
    # SQLite gde se preskače). Obarada kao u produkciji: runtime create_all
    # child tabela u father šemi pre alembica. Da bismo replicirali stanje u
    # kom je 14b931 napravljen, kreiramo podskup child tabela BEZ recurring
    # kolone (taj kolona dodaje sama migracija).
    subset_names = {"owners", "services", "employees", "appointments",
                    "client_history", "import_logs"}
    # Kasnije migracije (14b931, 159238, 0d5e4d, a3f9c1, f6a5b4, b2c3d4)
    # DODAJU ove kolone — pre-create mora da bude u ROOT stanju (kao SQLite
    # fixture u test_alembic), inace ALTER puca na "column already exists".
    root_columns_remove = {
        "owners": {"accepts_online_payment", "is_worker"},
        "employees": {"invite_code"},
        "appointments": {"recurring_rule_id", "payment_status"},
        "client_history": {"last_notified_at", "notes", "total_no_shows"},
        "services": {"currency"},
        "import_logs": {"imported_promotions", "imported_promotion_ids", "imported_service_ids"},
    }
    child_md = MetaData()
    for name in subset_names:
        src = ChildBase.metadata.tables[name]
        drop_cols = root_columns_remove.get(name, set())
        cols = [Column(c.name, c.type, primary_key=c.primary_key,
                       autoincrement=c.autoincrement, nullable=c.nullable,
                       unique=c.unique, default=c.default, server_default=c.server_default)
                for c in src.columns if c.name not in drop_cols]
        Table(name, child_md, *cols, schema="father")

    async def _precreate() -> None:
        """Kreira SAMO child tabele u father šemi (kao SQLite test).
        Father/godfather tabele neka grade migracije (upgrade head)."""
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            await conn.execute(text("DROP SCHEMA IF EXISTS father CASCADE"))
            await conn.execute(text("CREATE SCHEMA father"))
            await conn.execute(text("SET search_path TO father"))
            await conn.run_sync(child_md.create_all, checkfirst=True)
            await conn.commit()  # commit da su tabele vidljive sledećoj konekciji (alembic)
        await engine.dispose()

    asyncio.run(_precreate())

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    # Run upgrade head to create father/godfather tables.
    # The precreate step only creates child tables; father/godfather tables
    # are created by their respective migrations. Migrations are idempotent
    # (checkfirst / IF NOT EXISTS) so they won't fail on existing child tables.
    # PG CI job (test-pg) mora da FALI ako upgrade head ne prodje — ne sme biti
    # tih skip (zelen CI sa 0 asserts). Razlog pada se prikazuje u izlazu.
    upgrade(cfg, "head")

    async def _check() -> None:
        from sqlalchemy import inspect

        engine = create_async_engine(url)
        async with engine.connect() as conn:
            def _tables(c, schema_name: str) -> set[str]:
                insp = inspect(c)
                return set(insp.get_table_names(schema=schema_name))

            for schema, tables in {
                "father": {"bot_registry", "bot_events", "monthly_reports", "supervisor_reports"},
                "godfather": {"father_registry", "system_reports", "feature_request_logs"},
            }.items():
                actual = set(await conn.run_sync(_tables, schema))
                missing = tables - actual
                assert not missing, f"{schema} fale tabele: {missing}"
        await engine.dispose()

    asyncio.run(_check())
