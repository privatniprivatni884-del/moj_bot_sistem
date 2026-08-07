from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.models.base import Base


@pytest.fixture
async def sm():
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


@pytest.fixture(autouse=True)
def _no_network_currency(monkeypatch):
    async def _no_rate(*args, **kwargs):
        return None

    from src.services import currency as currency_mod

    monkeypatch.setattr(currency_mod, "_fetch_live_rate", _no_rate)
    currency_mod._RATE_CACHE.clear()
    yield
    currency_mod._RATE_CACHE.clear()
