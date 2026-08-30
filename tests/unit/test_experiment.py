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
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    # Fix metadata keys after stripping schemas
    _fix_metadata_keys()
    try:
        async with engine.begin() as conn:
            # Only create experiment tables to avoid duplicates from metadata aliases
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[
                    Experiment.__table__,
                    ExperimentVariant.__table__,
                    ExperimentAssignment.__table__,
                    ExperimentEvent.__table__,
                    ExperimentResult.__table__,
                ],
            )
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.mark.asyncio
async def test_create_experiment(sm: async_sessionmaker, monkeypatch):
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    exp = await create_experiment(
        name="test_exp",
        description="Test experiment",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {"prompt": "A"}, "weight": 1.0, "is_control": True},
            {"name": "variant_a", "config": {"prompt": "B"}, "weight": 1.0, "is_control": False},
        ],
        config={"traffic_allocation": {"control": 0.5, "variant_a": 0.5}},
    )

    assert isinstance(exp, Experiment)
    assert exp.id is not None
    assert exp.name == "test_exp"
    assert exp.description == "Test experiment"
    assert exp.status == "draft"
    assert exp.variant_type == "prompt"
    assert exp.traffic_allocation == {"control": 0.5, "variant_a": 0.5}

    async with sm() as session:
        variants = await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
        )
        variants = variants.scalars().all()
        assert len(variants) == 2
        names = {v.name for v in variants}
        assert names == {"control", "variant_a"}
        control = next(v for v in variants if v.name == "control")
        assert control.is_control is True
        variant_a = next(v for v in variants if v.name == "variant_a")
        assert variant_a.is_control is False


@pytest.mark.asyncio
async def test_start_experiment(sm: async_sessionmaker, monkeypatch):
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    exp = await create_experiment(
        name="test_start",
        description="",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
            {"name": "var", "config": {}, "weight": 1.0, "is_control": False},
        ],
        config={},
    )

    await start_experiment(exp.id)

    async with sm() as session:
        reloaded = await session.get(Experiment, exp.id)
        assert reloaded.status == "running"


@pytest.mark.asyncio
async def test_pause_experiment(sm: async_sessionmaker, monkeypatch):
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    exp = await create_experiment(
        name="test_pause",
        description="",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
            {"name": "var", "config": {}, "weight": 1.0, "is_control": False},
        ],
        config={},
    )
    await start_experiment(exp.id)
    await pause_experiment(exp.id)

    async with sm() as session:
        reloaded = await session.get(Experiment, exp.id)
        assert reloaded.status == "paused"


@pytest.mark.asyncio
async def test_conclude_experiment(sm: async_sessionmaker, monkeypatch):
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    exp = await create_experiment(
        name="test_conclude",
        description="",
        variant_type="prompt",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
            {"name": "var", "config": {}, "weight": 1.0, "is_control": False},
        ],
        config={},
    )
    await start_experiment(exp.id)

    async with sm() as session:
        variants = await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
        )
        variants = variants.scalars().all()
        var_id = next(v for v in variants if v.name == "var").id

    await conclude_experiment(exp.id, var_id)

    async with sm() as session:
        reloaded = await session.get(Experiment, exp.id)
        assert reloaded.status == "concluded"
        assert reloaded.winner_variant_id == var_id
        assert reloaded.concluded_at is not None


@pytest.mark.asyncio
async def test_get_experiment(sm: async_sessionmaker, monkeypatch):
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    exp = await create_experiment(
        name="test_get",
        description="Desc",
        variant_type="model",
        variants=[
            {"name": "control", "config": {}, "weight": 1.0, "is_control": True},
        ],
        config={},
    )

    found = await get_experiment(exp.id)
    assert found is not None
    assert found.id == exp.id
    assert found.name == "test_get"
    assert found.description == "Desc"

    not_found = await get_experiment(99999)
    assert not_found is None


@pytest.mark.asyncio
async def test_list_experiments(sm: async_sessionmaker, monkeypatch):
    import src.father.selfimprove.experiment as exp_mod

    monkeypatch.setattr(exp_mod, "get_sessionmaker", lambda _: sm)

    await create_experiment(
        name="exp1",
        description="",
        variant_type="prompt",
        variants=[{"name": "control", "config": {}, "weight": 1.0, "is_control": True}],
        config={},
    )
    await create_experiment(
        name="exp2",
        description="",
        variant_type="prompt",
        variants=[{"name": "control", "config": {}, "weight": 1.0, "is_control": True}],
        config={},
    )

    all_exps = await list_experiments(None)
    assert len(all_exps) >= 2
    names = {e.name for e in all_exps}
    assert "exp1" in names and "exp2" in names

    await start_experiment(all_exps[0].id)

    running = await list_experiments("running")
    assert all(e.status == "running" for e in running)
    assert len(running) >= 1
