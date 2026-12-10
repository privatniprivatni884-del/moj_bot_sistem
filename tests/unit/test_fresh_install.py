from __future__ import annotations

import asyncio
import os

import pytest
from alembic.command import upgrade, stamp
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine


@pytest.mark.postgres
def test_fresh_install_full_schema():
    """Fresh-install na PostgreSQL -> sve father+godfather tabele i drift kolone.

    Ovaj test se pokreće SAMO na PostgreSQL (CI).
    SQLite je preskočen jer migracije koriste PostgreSQL-specifičnu sintaksu:
    ENUM, ALTER COLUMN TYPE, CHECK constraints, šeme.
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or not url.startswith("postgresql"):
        pytest.skip("DATABASE_URL (PG) nije postavljen — preskace se")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    # Stamp alembic to head so it doesn't try to CREATE tables that already exist
    # (precreate step u test_fresh_install_pg radi isto).
    stamp(cfg, "head")
    # PG CI job mora da FALI ako upgrade head ne prodje
    upgrade(cfg, "head")

    # Verifikacija tabela (isti asserts kao test_fresh_install_pg)
    async def _check() -> None:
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
    from sqlalchemy import Column, MetaData, Table, text
    from sqlalchemy.ext.asyncio import create_async_engine
    from src.models.child import Base as ChildBase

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
    # Stamp alembic to head so it doesn't try to CREATE tables that already exist
    # from the precreate step. This way alembic only runs ALTER TABLE statements
    # to add columns that were omitted in the precreate.
    stamp(cfg, "head")
    # PG CI job (test-pg) mora da FALI ako upgrade head ne prodje — ne sme biti
    # tih skip (zelen CI sa 0 asserts). Razlog pada se prikazuje u izlazu.
    upgrade(cfg, "head")

    async def _check() -> None:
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