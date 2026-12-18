"""Tests for clone plan functionality."""
from __future__ import annotations

from contextlib import asynccontextmanager

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tests.helpers import _child_tables


@pytest_asyncio.fixture
async def clone_plan_session(tmp_db_path):
    engine = create_async_engine(tmp_db_path, echo=False)
    async with engine.begin() as conn:
        for table in _child_tables():
            await conn.run_sync(table.create)
    sm = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def _cm(db_cfg, bot_id):
        async with sm() as session:
            yield session

    yield _cm, engine
    await engine.dispose()

