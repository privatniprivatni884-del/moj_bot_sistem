import pytest
from src.config import DatabaseConfig
from src.father.selfimprove.ml_conflict_resolver import (
    persist_resolution_outcome, predict_conflict_resolution,
)
from src.models.father import FATHER_SCHEMA, ConflictResolutionTraining, CrossBotConflict


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from src.models.base import Base
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema; t.schema = None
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
    monkeypatch.setattr("src.father.selfimprove.ml_conflict_resolver.get_sessionmaker", lambda _cfg: sm)


async def test_persist_auto_outcome(sm, db_cfg):
    conflict = CrossBotConflict(template="frizer", question_hash="h", question_text="q",
                                conflicting_answers='["a","b"]', resolution="pending")
    await persist_resolution_outcome(db_cfg, conflict, resolution="auto", answer="a")
    async with sm() as session:
        from sqlalchemy import select
        rows = (await session.execute(select(ConflictResolutionTraining))).scalars().all()
    assert len(rows) == 1
    assert rows[0].resolution == "auto"
