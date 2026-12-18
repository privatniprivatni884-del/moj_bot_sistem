"""Tests for onboarding functionality."""
from __future__ import annotations

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from tests.helpers import _child_tables


@pytest_asyncio.fixture
async def session(tmp_db_path):
    engine = create_async_engine(tmp_db_path, echo=False)
    async with engine.begin() as conn:
        for table in _child_tables():
            await conn.run_sync(table.create)
    async with AsyncSession(engine) as s:
        yield s
