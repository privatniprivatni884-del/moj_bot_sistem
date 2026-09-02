import pytest
from sqlalchemy import select
from src.config import DatabaseConfig
from src.father.selfimprove.experiment import (
    create_experiment, start_experiment, pause_experiment, conclude_experiment,
    validate_bandit_config
)
from src.models.father import FATHER_SCHEMA, Experiment, ExperimentVariant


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
    monkeypatch.setattr("src.father.selfimprove.experiment.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_state.get_sessionmaker", lambda _cfg: sm)


async def test_create_experiment_with_bandit_config(sm, db_cfg):
    """Test creating experiment with valid bandit config."""
    from src.father.selfimprove.experiment import create_experiment
    
    exp = await create_experiment(db_cfg, {
        "name": "test-exp",
        "template": "frizer",
        "variant_type": "price",
        "bandit_enabled": True,
        "bandit_type": "thompson_binary",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "bandit_reward_type": "binary",
    })
    
    assert exp.id is not None
    assert exp.bandit_enabled is True
    assert exp.bandit_type == "thompson_binary"
    assert exp.bandit_config == {"alpha": 1.0, "beta": 1.0}
    assert exp.bandit_reward_type == "binary"


async def test_create_experiment_invalid_bandit_type(sm, db_cfg):
    """Test that invalid bandit_type is rejected."""
    from src.father.selfimprove.experiment import create_experiment
    
    with pytest.raises(ValueError, match="bandit_type"):
        await create_experiment(db_cfg, {
            "name": "test-exp",
            "template": "frizer",
            "variant_type": "price",
            "bandit_enabled": True,
            "bandit_type": "invalid_type",
            "bandit_config": {},
            "bandit_reward_type": "binary",
        })


async def test_start_experiment_activates_bandit(sm, db_cfg):
    """Test that starting experiment activates bandit allocation."""
    from src.father.selfimprove.experiment import create_experiment, start_experiment
    from src.models.father import Experiment
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="draft", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    await start_experiment(db_cfg, exp_id=1)
    
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "running"
        assert exp.bandit_enabled is True


async def test_pause_experiment_pauses_bandit(sm, db_cfg):
    """Test that pausing experiment pauses bandit allocation."""
    from src.father.selfimprove.experiment import create_experiment, start_experiment, pause_experiment
    from src.models.father import Experiment
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="running", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    await start_experiment(db_cfg, exp_id=1)
    await pause_experiment(db_cfg, exp_id=1)
    
    async with sm() as session:
        from sqlalchemy import select
        from src.models.father import Experiment
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "paused"


async def test_conclude_experiment_stops_bandit(sm, db_cfg):
    """Test that concluding experiment stops bandit allocation."""
    from src.father.selfimprove.experiment import conclude_experiment
    from src.models.father import Experiment, ExperimentVariant
    
    async with sm() as session:
        exp = Experiment(
            name="test-exp", template="frizer", variant_type="price",
            status="running", bandit_enabled=True, bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary"
        )
        session.add(exp)
        await session.flush()
        
        # Add a variant to the experiment
        variant = ExperimentVariant(
            experiment_id=1, name="control", config={}, weight=1.0,
            is_control=True, bandit_reward_type="binary"
        )
        session.add(variant)
        await session.flush()
        variant_id = variant.id
        
        exp_id = 1
        await session.commit()
    
    await conclude_experiment(db_cfg, exp_id=1, winner_variant_id=variant_id)
    
    async with sm() as session:
        from sqlalchemy import select
        from src.models.father import Experiment
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "concluded"


async def test_validate_bandit_config(sm, db_cfg):
    """Test bandit config validation."""
    from src.father.selfimprove.experiment import validate_bandit_config
    
    # Valid thompson_binary config
    await validate_bandit_config("thompson_binary", {"alpha": 1.0, "beta": 1.0}, "binary")
    
    # Invalid thompson_binary config (missing beta)
    with pytest.raises(ValueError, match="thompson_binary requires"):
        await validate_bandit_config("thompson_binary", {"alpha": 1.0}, "binary")
    
    # Invalid bandit_type
    with pytest.raises(ValueError, match="Invalid bandit_type"):
        await validate_bandit_config("invalid_type", {}, "binary")
    
    # Invalid reward_type
    with pytest.raises(ValueError, match="Invalid bandit_reward_type"):
        await validate_bandit_config("thompson_binary", {"alpha": 1.0, "beta": 1.0}, "invalid_reward")