"""Integration test configuration - supports PostgreSQL (when DATABASE_URL is set).

PostgreSQL is required for integration tests. Set DATABASE_URL environment variable.
"""

import os
import re
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.config import (
    DatabaseConfig,
)
from src.models.base import Base
from tests.helpers import SqliteDbCfg  # noqa: F401 — re-export za integration testove

# No schema patching - we'll handle schema in the test fixture by creating tables in the correct schema


def _get_test_db_config() -> DatabaseConfig:
    """Get test database config - PostgreSQL required via DATABASE_URL."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set - PostgreSQL required for integration tests")
    match = re.match(r'postgresql\+asyncpg://([^:]+):([^@]+)@([^:]+):(\d+)/(.+)', database_url)
    if not match:
        pytest.fail(f"Invalid DATABASE_URL format: {database_url}")
    user, password, host, port, database = match.groups()
    return DatabaseConfig(
        host=host,
        port=int(port),
        user=user,
        password=password,
        database=database,
        db_schema="father"
    )


# Register JSONB -> JSON compilation for SQLite (needed if any SQLite tests exist)
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest_asyncio.fixture
async def app_db():
    """Create a PostgreSQL test database."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set - PostgreSQL required")

    engine = create_async_engine(database_url)
    async with engine.begin() as conn:
        # Create schemas
        for schema in ["father", "father2", "godfather"]:
            await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    yield SimpleNamespace(engine=engine, sm=sm, path=None)
    await engine.dispose()


@pytest_asyncio.fixture
async def test_db_cfg() -> DatabaseConfig:
    """Test database config from DATABASE_URL."""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        pytest.skip("DATABASE_URL not set")
    match = re.match(r'postgresql\+asyncpg://([^:]+):([^@]+)@([^:]+):(\d+)/(.+)', database_url)
    if not match:
        pytest.fail(f"Invalid DATABASE_URL format: {database_url}")
    user, password, host, port, database = match.groups()
    return DatabaseConfig(
        host=host,
        port=int(port),
        user=user,
        password=password,
        database=database,
        db_schema="father"
    )

