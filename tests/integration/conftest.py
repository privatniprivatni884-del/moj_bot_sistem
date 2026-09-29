"""Integration test configuration - patch get_sessionmaker before any imports.
Supports both PostgreSQL (when DATABASE_URL is set) and SQLite (fallback).
"""

import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

import src
import src.database as db_mod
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

# UVEZI mock iz root conftest-a
from tests.conftest import REAL_GET_SESSIONMAKER, _mock_get_sessionmaker

# Global test sessionmaker storage
_test_db_ctx = None

# Store original schemas at import time (OBJECT keys!)
original_schemas = {}
for t in Base.metadata.tables.values():
    if t.schema:
        original_schemas[t] = t.schema
        t.schema = None

# Patch at module level BEFORE any imports that use get_sessionmaker
src.database.get_sessionmaker = _mock_get_sessionmaker


def _get_test_db_config() -> DatabaseConfig:
    """Get test database config - use PostgreSQL if DATABASE_URL is set, otherwise SQLite."""
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        match = re.match(r'postgresql\+asyncpg://([^:]+):([^@]+)@([^:]+):(\d+)/(.+)', database_url)
        if match:
            user, password, host, port, database = match.groups()
            return DatabaseConfig(
                host=host,
                port=int(port),
                user=user,
                password=password,
                database=database,
                db_schema="father"
            )
    return DatabaseConfig(
        host="",
        port=1,
        user="",
        password="",
        database="",
        db_schema="father"
    )


class SqliteDbCfg(DatabaseConfig):
    """Database config for integration tests - uses PostgreSQL if DATABASE_URL is set, otherwise SQLite."""
    url_override: str = ""

    @property
    def url(self) -> str:
        database_url = os.environ.get("DATABASE_URL")
        if database_url:
            return database_url
        return self.url_override or super().url


class TestDatabaseConfig(DatabaseConfig):
    """Test database config - uses PostgreSQL if DATABASE_URL is set, otherwise SQLite."""
    host: str = ""
    port: int = 1
    user: str = ""
    password: str = ""
    database: str = ""
    db_schema: str = "father"

    @property
    def url(self) -> str:
        database_url = os.environ.get("DATABASE_URL")
        if database_url:
            return database_url
        return "sqlite+aiosqlite:///:memory:"


def _cfg(path: Path, schema: str) -> SqliteDbCfg:
    return SqliteDbCfg(
        host="", port=0, user="", password="", database="",
        db_schema=schema, url_override=f"sqlite+aiosqlite:///{path}",
    )


def make_child_cfg(db_path: Path, owner_id: int = 555000111) -> Config:
    db_cfg = SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema="testbot",
        url_override=f"sqlite+aiosqlite:///{db_path}",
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
        godfather=GodfatherConfig(api_key="test_key"),
    )


@pytest_asyncio.fixture
async def app_db(tmp_path: Path):
    """Create a PostgreSQL-compatible test database."""
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        # Use PostgreSQL
        engine = create_async_engine(database_url)
        async with engine.begin() as conn:
            # Create schemas
            for schema in ["father", "father2", "godfather"]:
                await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        yield SimpleNamespace(engine=engine, sm=sm, path=None)
        await engine.dispose()
    else:
        # SQLite fallback
        db_path = tmp_path / "integration.db"
        engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

        @event.listens_for(engine.sync_engine, "connect")
        def _attach(dbapi_conn, _rec):
            cur = dbapi_conn.cursor()
            cur.execute(f"ATTACH DATABASE '{db_path}' AS father")
            cur.execute(f"ATTACH DATABASE '{db_path}' AS godfather")
            cur.close()

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        sm = async_sessionmaker(engine, expire_on_commit=False)

        def register(cfg: DatabaseConfig) -> None:
            key = db_mod._engine_key(cfg)
            db_mod._engines[key] = engine
            db_mod._sessionmakers[key] = sm

        yield SimpleNamespace(engine=engine, sm=sm, path=db_path, register=register)

        await engine.dispose()


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest.fixture(scope="session", autouse=True)
def _integration_mock_get_sessionmaker(_init_test_db):
    """
    Session-scoped mock za integration suite.
    Postavlja mock na početku sesije, vraća pravi na kraju.
    """
    import src.database as db_mod
    db_mod.get_sessionmaker = _mock_get_sessionmaker
    try:
        yield
    finally:
        db_mod.get_sessionmaker = REAL_GET_SESSIONMAKER


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest.fixture(scope="session", autouse=True)
def _init_test_db():
    global _test_db_ctx
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        # PostgreSQL - use the CI database
        engine = create_async_engine(database_url)

        async def _init():
            global _test_db_ctx
            async with engine.begin() as conn:
                for schema in ["father", "father2", "godfather"]:
                    await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
                await conn.run_sync(Base.metadata.create_all)

        import asyncio
        asyncio.run(_init())

        _test_db_ctx = async_sessionmaker(engine, expire_on_commit=False)
        yield

        asyncio.run(engine.dispose())
    else:
        # SQLite
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        import asyncio

        async def _init():
            global _test_db_ctx
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        asyncio.run(_init())

        _test_db_ctx = async_sessionmaker(engine, expire_on_commit=False)
        yield

        # Restore schemas at session end (OBJECT keys!)
        for t, s in original_schemas.items():
            if t in Base.metadata.tables:
                t.schema = s

        asyncio.run(engine.dispose())



def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest.fixture(scope="session", autouse=True)
def _integration_mock_get_sessionmaker(_init_test_db):
    """
    Session-scoped mock za integration suite.
    Postavlja mock na početku sesije, vraća pravi na kraju.
    """
    import src.database as db_mod
    db_mod.get_sessionmaker = _mock_get_sessionmaker
    try:
        yield
    finally:
        db_mod.get_sessionmaker = REAL_GET_SESSIONMAKER


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)

