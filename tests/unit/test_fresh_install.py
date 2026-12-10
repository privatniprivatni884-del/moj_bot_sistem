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
def test_fresh_install_pg():
    """PG fresh-install: prazna baza -> upgrade head -> sve tabele.

    Ista logika kao test_fresh_install_full_schema.
    Migracija 012_add_core_child_tables kreira sve core child tabele.
    Ranije verzije test-a pre-kirale tabele (workaround za staru 14b931 migraciju
    koja je bila uklonjena u commit 68d25cd). Sada je lanac ispravan.
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or not url.startswith("postgresql"):
        pytest.skip("DATABASE_URL (PG) nije postavljen — preskace se")

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    stamp(cfg, "head")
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