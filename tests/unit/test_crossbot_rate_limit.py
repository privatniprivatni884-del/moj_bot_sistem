import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_rate_limit import acquire_slot
from src.models.father import FATHER_SCHEMA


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
    monkeypatch.setattr("src.father.selfimprove.crossbot_rate_limit.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setenv("CROSS_BOT_RATE_PER_BOT_DAY", "2")
    monkeypatch.setenv("CROSS_BOT_RATE_TEMPLATE_DAY", "100")


async def test_slot_exhausted_after_budget(sm, db_cfg):
    assert await acquire_slot(db_cfg, "bot-1", "frizer") is True
    assert await acquire_slot(db_cfg, "bot-1", "frizer") is True
    assert await acquire_slot(db_cfg, "bot-1", "frizer") is False
