import pytest
from sqlalchemy import select
from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_experiment import maybe_assign_experiment
from src.models.father import FATHER_SCHEMA, Experiment, ExperimentVariant, CrossBotExperiment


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
    monkeypatch.setattr("src.father.selfimprove.crossbot_experiment.get_sessionmaker", lambda _cfg: sm)


async def test_no_active_experiment_no_assignment(sm, db_cfg):
    # seed a DRAFT experiment (not running) -> should not assign
    async with sm() as session:
        session.add(Experiment(name="e", status="draft", variant_type="a/b"))
        await session.commit()
    assigned = await maybe_assign_experiment(db_cfg, "bot-1", "frizer", "propagated")
    assert assigned is False
