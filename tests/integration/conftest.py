"""Integration test configuration - patch get_sessionmaker before any imports."""

import os
os.environ.setdefault("CROSS_TEMPLATE_EXPERIMENTS", "true")

import pytest
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from src.models import Base
import src.database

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
