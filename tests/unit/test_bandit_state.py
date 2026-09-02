import pytest
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_state import get_bandit_state, upsert_bandit_state, get_all_bandit_states
from src.models.father import FATHER_SCHEMA, BanditState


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
    monkeypatch.setattr("src.father.selfimprove.bandit_state.get_sessionmaker", lambda _cfg: sm)


async def test_upsert_and_get(sm, db_cfg):
    state = await upsert_bandit_state(
        db_cfg, 1, 1,
        alpha=2.5, beta=1.5, pulls=10, rewards=7.0,
        mu=0.7, sigma2=0.1, n_obs=20,
        ucb_sum_rewards=5.0, ucb_n_pulls=15,
        contextual_A=[[1.0, 0.1], [0.1, 1.0]],
        contextual_b=[0.5, 0.3]
    )
    assert state.id is not None
    assert state.experiment_id == 1
    assert state.variant_id == 1
    assert state.alpha == 2.5
    assert state.beta == 1.5
    assert state.pulls == 10
    assert state.rewards == 7.0
    assert state.mu == 0.7
    assert state.sigma2 == 0.1
    assert state.n_obs == 20
    assert state.ucb_sum_rewards == 5.0
    assert state.ucb_n_pulls == 15
    assert state.contextual_A == [[1.0, 0.1], [0.1, 1.0]]
    assert state.contextual_b == [0.5, 0.3]

    retrieved = await get_bandit_state(sm, 1, 1)
    assert retrieved is not None
    assert retrieved.alpha == 2.5
    assert retrieved.beta == 1.5


async def test_upsert_updates_existing(sm, db_cfg):
    await upsert_bandit_state(db_cfg, 2, 2, alpha=1.0, beta=1.0)
    state = await upsert_bandit_state(db_cfg, 2, 2, alpha=3.0, beta=2.0, pulls=5)
    assert state.alpha == 3.0
    assert state.beta == 2.0
    assert state.pulls == 5


async def test_get_all_by_experiment(sm, db_cfg):
    await upsert_bandit_state(db_cfg, 10, 1, alpha=1.0)
    await upsert_bandit_state(db_cfg, 10, 2, alpha=2.0)
    await upsert_bandit_state(db_cfg, 11, 1, alpha=3.0)

    states = await get_all_bandit_states(sm, 10)
    assert len(states) == 2
    assert {s.variant_id for s in states} == {1, 2}

    states11 = await get_all_bandit_states(sm, 11)
    assert len(states11) == 1
    assert states11[0].variant_id == 1
