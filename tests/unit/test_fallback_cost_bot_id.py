from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig
from src.father.routes.fallback import _log_cost
from src.models.father import AiCostLog


@pytest.fixture
async def sm():
    from src.models.base import Base

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.mark.asyncio
async def test_fallback_log_cost_persists_bot_id(sm, monkeypatch):
    async with sm() as session:
        await _log_cost(session, "gpt-test", 10, True, bot_id="BOT-123")
        row = (await session.execute(select(AiCostLog))).scalar_one()
        assert row.bot_id == "BOT-123"
        assert row.agent_role == "fallback"
        assert row.model == "gpt-test"
        assert row.duration_ms == 10
        assert row.success is True
        assert row.cost == 0.0
        assert row.input_tokens == 0
        assert row.output_tokens == 0