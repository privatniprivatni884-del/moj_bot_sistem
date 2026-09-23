"""Integration test configuration - patch get_sessionmaker before any imports."""

import os

os.environ.setdefault("CROSS_TEMPLATE_EXPERIMENTS", "true")

from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import event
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

# Global test sessionmaker storage
_test_db_ctx = None


def _mock_get_sessionmaker(_cfg):
    """Mock get_sessionmaker that returns the test sessionmaker."""
    global _test_db_ctx
    if _test_db_ctx is None:
        raise RuntimeError("Test sessionmaker not initialized.")
    return _test_db_ctx


# Patch at module level BEFORE any imports that use get_sessionmaker
src.database.get_sessionmaker = _mock_get_sessionmaker


# Store original schemas
original_schemas = {}
for t in Base.metadata.tables.values():
    if t.schema:
        original_schemas[t.name] = t.schema
        t.schema = None


class SqliteDbCfg(DatabaseConfig):
    """SQLite database config for integration tests."""
    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


class TestDatabaseConfig(DatabaseConfig):
    """Test database config for SQLite - use a proper DatabaseConfig object."""
    host: str = ""
    port: int = 1
    user: str = ""
    password: str = ""
    database: str = ""
    db_schema: str = "father"

    @property
    def url(self) -> str:
        return "sqlite+aiosqlite:///:memory:"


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
def _init_test_db():
    global _test_db_ctx
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    import asyncio

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    asyncio.run(_init())

    global _test_db_ctx
    _test_db_ctx = async_sessionmaker(engine, expire_on_commit=False)
    yield
    asyncio.run(engine.dispose())

    # Restore schemas
    for t, s in original_schemas.items():
        if t in Base.metadata.tables:
            Base.metadata.tables[t].schema = s
