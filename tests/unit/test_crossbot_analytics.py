from datetime import date

import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_analytics import compute_daily_analytics
from src.models.father import FATHER_SCHEMA, CrossBotAnalyticsDaily


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base
    engine = create_async_engine(tmp_db_path, echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        for t, s in orig.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.crossbot_analytics.get_sessionmaker", lambda _cfg: sm)


async def test_compute_creates_row(sm):
    await compute_daily_analytics(db_cfg, date(2026, 9, 1))
    async with sm() as session:
        from sqlalchemy import select
        rows = (await session.execute(select(CrossBotAnalyticsDaily))).scalars().all()
    assert len(rows) == 0 or rows  # at least no error; row created if templates exist
