"""PostgreSQL integration infrastructure tests.

Run with: TEST_DATABASE_URL=postgresql://user:pass@host/db pytest -m postgres tests/integration/test_postgres_infra.py
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src import database as db_mod
from src.config import (
    BotConfig,
    Config,
    DatabaseConfig,
    GodfatherConfig,
    ScheduleItem,
    ServiceItem,
)
from src.models.base import Base
from src.models.child import Appointment, Service
from src.models.father import BotRegistry
from src.models.godfather import SystemReport
from src.security import encrypt_token

MASTER_KEY_HEX = "ab" * 32


class PostgresDbCfg(DatabaseConfig):
    """PostgreSQL database config using TEST_DATABASE_URL."""

    @property
    def url(self) -> str:
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not set, skipping Postgres integration tests")
        return url


def make_child_cfg(schema: str, owner_id: int = 555000111) -> Config:
    db_cfg = PostgresDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema=schema,
    )
    return Config(
        bot=BotConfig(
            token_encrypted=encrypt_token("123456:TEST-TOKEN"),
            owner_id=owner_id,
            template="frizer",
            location="Centar",
            booking_horizon_days=30,
            services=[ServiceItem(name="Šišanje", duration_minutes=30, price=1500)],
            schedule=[
                ScheduleItem(day_of_week=d, start_time="09:00", end_time="17:00") for d in range(7)
            ],
        ),
        database=db_cfg,
        godfather=GodfatherConfig(api_key=MASTER_KEY_HEX),
    )




@pytest_asyncio.fixture(scope="session")
async def pg_engine():
    """Create a shared PostgreSQL engine for the test session."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    engine = create_async_engine(url)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture(scope="session")
async def pg_schemas(pg_engine):
    """Create and clean up isolated schemas for the test session."""
    test_id = uuid.uuid4().hex[:8]
    child_schema = f"test_child_{test_id}"
    father_schema = f"test_father_{test_id}"
    godfather_schema = f"test_godfather_{test_id}"

    async with pg_engine.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {child_schema}"))
        await conn.execute(text(f"CREATE SCHEMA {father_schema}"))
        await conn.execute(text(f"CREATE SCHEMA {godfather_schema}"))
        await conn.execute(text(f"GRANT ALL ON SCHEMA {child_schema} TO PUBLIC"))
        await conn.execute(text(f"GRANT ALL ON SCHEMA {father_schema} TO PUBLIC"))
        await conn.execute(text(f"GRANT ALL ON SCHEMA {godfather_schema} TO PUBLIC"))

    yield SimpleNamespace(
        child=child_schema,
        father=father_schema,
        godfather=godfather_schema,
    )

    async with pg_engine.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA {child_schema} CASCADE"))
        await conn.execute(text(f"DROP SCHEMA {father_schema} CASCADE"))
        await conn.execute(text(f"DROP SCHEMA {godfather_schema} CASCADE"))


@pytest_asyncio.fixture
async def pg_app_db(pg_engine, pg_schemas):
    """Create tables in the isolated schemas."""
    async with pg_engine.begin() as conn:
        await conn.execute(text(f"SET search_path TO {pg_schemas.child}"))
        await conn.run_sync(Base.metadata.create_all)

    sm = async_sessionmaker(pg_engine, expire_on_commit=False)

    def register(cfg):
        key = f"{cfg.url}|{cfg.db_schema}"
        db_mod._engines[key] = pg_engine
        db_mod._sessionmakers[key] = sm

    yield SimpleNamespace(
        engine=pg_engine,
        sm=sm,
        path="postgres",
        register=register,
        schemas=pg_schemas,
    )


@pytest.mark.postgres
async def test_postgres_schemas_created(pg_app_db):
    """Verify all three schemas exist and are accessible."""
    async with pg_app_db.engine.connect() as conn:
        child_tables = await conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'test_child_'")
        )
        father_tables = await conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema LIKE 'test_father_%'")
        )
        gf_tables = await conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema LIKE 'test_godfather_%'")
        )

    child = child_tables.scalars().all()
    father = father_tables.scalars().all()
    gf = gf_tables.scalars().all()

    # At minimum, alembic_version should exist in each
    assert any("alembic_version" in t for t in child)
    assert any("alembic_version" in t for t in father)
    assert any("alembic_version" in t for t in gf)


@pytest.mark.postgres
async def test_models_query_through_schemas(pg_app_db):
    """Test that models work correctly with schema isolation."""
    async with pg_app_db.sm() as session:
        session.add(SystemReport(
            father_id="f1",
            report_date=datetime.now(timezone.utc),
            total_bots=5,
            active_bots=3,
            total_revenue=10000.0,
            total_appointments=50,
            total_clients=20,
            trends="rast",
        ))
        await session.commit()

        reports = (await session.execute(select(SystemReport))).scalars().all()
        bots = (await session.execute(select(BotRegistry))).scalars().all()
        appts = (await session.execute(select(Appointment))).scalars().all()

    assert len(reports) == 1
    assert reports[0].father_id == "f1"
    assert reports[0].total_bots == 5
    assert bots == []
    assert appts == []


@pytest.mark.postgres
async def test_schema_isolation(pg_app_db):
    """Verify schemas are properly isolated - no cross-contamination."""
    async with pg_app_db.sm() as session:
        # Insert into child schema
        session.add(Service(
            owner_id=1,
            name="Test Service",
            duration_minutes=30,
            price=1000,
            is_active=True,
        ))
        await session.commit()

    # Query from child schema - should find the service
    async with pg_app_db.sm() as session:
        services = (await session.execute(select(Service))).scalars().all()
        assert len(services) == 1
        assert services[0].name == "Test Service"

    # Father schema should not see child tables
    async with pg_app_db.engine.connect() as conn:
        result = await conn.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'test_father_'")
        )
        father_tables = result.scalars().all()
        # Father should have its own tables, not child tables
        assert all("service" not in t.lower() for t in father_tables)
