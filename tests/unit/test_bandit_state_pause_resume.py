import pytest
from sqlalchemy import select
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_state import get_bandit_state, upsert_bandit_state, get_all_bandit_states
from src.father.selfimprove.experiment import pause_experiment, start_experiment
from src.models.father import FATHER_SCHEMA, BanditState, Experiment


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
    from src.config import DatabaseConfig
    from src.models.father import FATHER_SCHEMA
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.bandit_state.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.experiment.get_sessionmaker", lambda _cfg: sm)


async def test_pause_preserves_bandit_state(sm, db_cfg):
    # Create experiment
    async with sm() as session:
        exp = Experiment(name="test-exp", template="frizer", status="running", 
                         variant_type="price", bandit_enabled=True)
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    # Create bandit state with specific posterior
    await upsert_bandit_state(db_cfg, experiment_id=1, variant_id=1, alpha=10.0, beta=2.0, pulls=100, rewards=80.0)
    
    # Pause experiment
    await pause_experiment(db_cfg, exp_id=1)
    
    # Verify experiment is paused
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "paused"
    
    # Verify bandit state is preserved
    state = await get_bandit_state(db_cfg, 1, 1)
    assert state is not None
    assert state.alpha == 10.0
    assert state.beta == 2.0
    
    # Resume experiment
    await start_experiment(db_cfg, exp_id=1)
    
    # Verify experiment is running
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "running"
    
    # Verify bandit state is still preserved
    state = await get_bandit_state(db_cfg, 1, 1)
    assert state is not None
    assert state.alpha == 10.0
    assert state.beta == 2.0


async def test_new_experiment_starts_fresh(sm, db_cfg):
    # Create new experiment
    async with sm() as session:
        exp = Experiment(name="new-exp", template="frizer", status="running", 
                         variant_type="price", bandit_enabled=True)
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    # New experiment should have no bandit state
    states = await get_all_bandit_states(sm, 999)
    assert len(states) == 0
