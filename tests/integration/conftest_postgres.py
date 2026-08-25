"""PostgreSQL integration test configuration.

Uses TEST_DATABASE_URL environment variable for connection.
Creates isolated schemas per test session for isolation.
Requires TEST_DATABASE_URL environment variable to be set.
Marked with @pytest.mark.postgres.
"""
from __future__ import annotations

import os
import uuid
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import text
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
from src.security import encrypt_token

MASTER_KEY_HEX = "ab" * 32


@pytest.fixture(autouse=True)
def master_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", MASTER_KEY_HEX)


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
