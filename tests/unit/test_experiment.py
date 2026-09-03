from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.father.selfimprove.experiment import (
    conclude_experiment,
    create_experiment,
    get_experiment,
    list_experiments,
    pause_experiment,
    start_experiment,
)
from src.models import (
    Experiment,
    ExperimentAssignment,
    ExperimentEvent,
    ExperimentResult,
    ExperimentVariant,
)
from src.models.base import Base


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


def _fix_metadata_keys():
    """Fix metadata keys after schema stripping for experiment tables only."""
    exp_tables = {
        "f_experiments",
        "f_experiment_variants",
        "f_experiment_assignments",
        "f_experiment_events",
        "f_experiment_results",
    }
    for key, table in list(Base.metadata.tables.items()):
        if key.startswith("father.") and key.replace("father.", "", 1) in exp_tables:
            new_key = key.replace("father.", "", 1)
            Base.metadata._add_table(new_key, table.schema, table)


@pytest.fixture
async def sm():
    """Override conftest sm fixture with metadata fix and JSONB support."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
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
        for t, s in original_schemas.items():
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


async def test_create_experiment(sm, db_cfg):
    """Test creating experiment with bandit config."""
    from src.father.selfimprove.experiment import create_experiment
    
    exp = await create_experiment(db_cfg, {
        "name": "test_get",
        "description": "Desc",
        "variant_type": "model",
        "variants": [
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
        ],
        "config": {},
    })
    assert exp.name == "test_get"


async def test_start_experiment(sm, db_cfg):
    from src.father.selfimprove.experiment import create_experiment, start_experiment
    
    async with sm() as session:
        from src.models.father import Experiment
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
        from sqlalchemy import select
        from src.models.father import Experiment
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "running"


async def test_pause_experiment(sm, db_cfg):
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


async def test_conclude_experiment(sm, db_cfg):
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
        exp = (await session.execute(
            select(Experiment).where(Experiment.id == 1)
        )).scalar_one()
        assert exp.status == "concluded"


async def test_get_experiment(sm, db_cfg):
    from src.father.selfimprove.experiment import get_experiment
    from src.models.father import Experiment
    
    async with sm() as session:
        exp = Experiment(name="test", template="frizer", variant_type="model")
        session.add(exp)
        await session.commit()
        exp_id = exp.id
    
    exp = await get_experiment(db_cfg, exp_id=1)
    assert exp.name == "test"


async def test_list_experiments(sm, db_cfg):
    from src.father.selfimprove.experiment import list_experiments
    from src.models.father import Experiment
    
    async with sm() as session:
        session.add(Experiment(name="e1", variant_type="a"))
        session.add(Experiment(name="e2", variant_type="b"))
        await session.commit()
    
    exps = await list_experiments(db_cfg, status=None)
    assert len(exps) >= 2
