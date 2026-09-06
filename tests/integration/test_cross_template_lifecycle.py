"""Integration tests for cross-template experiment full lifecycle and safety features (SI-5 v2-4)."""
import os

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

os.environ.setdefault("CROSS_TEMPLATE_EXPERIMENTS", "true")

from src.models import Base
from src.models.father import (
    CrossBotExperimentEntry,
    CrossBotKBEntry,
    CrossTemplateBridge,
    Experiment,
    ExperimentVariant,
)


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest.fixture
async def db_ctx():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    # Strip schemas from tables (like tests/unit/conftest.py does)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        yield sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture(autouse=True)
def _mock_sessionmaker(db_ctx, monkeypatch):
    """Mock get_sessionmaker to return the test sessionmaker."""
    monkeypatch.setattr("src.father.selfimprove.cross_template_experiment.get_sessionmaker", lambda _cfg: db_ctx)
    monkeypatch.setattr("src.father.selfimprove.cross_template.get_sessionmaker", lambda _cfg: db_ctx)
    monkeypatch.setattr("src.father.selfimprove.cross_template_scheduler.get_sessionmaker", lambda _cfg: db_ctx)


def _make_experiment(session, exp_id=1, template="tpl_a", targets=None, cross_template_enabled=True):
    exp = Experiment(
        id=exp_id,
        name="ct-exp",
        template=template,
        status="running",
        variant_type="ab",
        traffic_allocation={"control": "A", "variants": ["B"], "canary": 0.1},
        cross_template_enabled=cross_template_enabled,
        source_template=template,
        target_templates=targets or ["tpl_b"],
        bridge_strategy="auto",
        propagation_mode="canary",
        holdout_percentage=0.0,
    )
    session.add(exp)
    session.flush()
    v1 = ExperimentVariant(id=10, experiment_id=exp_id, name="A", is_control=True, config={"answer": "A"})
    v2 = ExperimentVariant(id=11, experiment_id=exp_id, name="B", is_control=False, config={"answer": "B"})
    session.add_all([v1, v2])
    return exp


def _make_bridge(session, bridge_id=1, source="tpl_a", target="tpl_b", status="paused"):
    b = CrossTemplateBridge(
        id=bridge_id,
        source_template=source,
        target_template=target,
        industry_category="cat",
        similarity_score=0.9,
        status=status,
        canary_percentage=0.1,
        source_template_version="1.0",
        target_template_version="1.0",
        current_experiments=0,
        max_concurrent_experiments=3,
    )
    session.add(b)
    session.flush()
    return b


@pytest.mark.asyncio
async def test_full_lifecycle_propagates_winner(db_ctx):
    from src.father.selfimprove.cross_template import promote_canary
    from src.father.selfimprove.cross_template_experiment import (
        propagate_winning_variant,
        start_experiment_with_bridges,
    )
    sm = db_ctx
    async with sm() as session:
        exp = _make_experiment(session)
        bridge = _make_bridge(session, status="paused")
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id

    async with sm() as session:
        variants = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
        )).scalars().all()
        non_control = next(v for v in variants if not v.is_control)
        winner_id = non_control.id

    await start_experiment_with_bridges(None, exp_id)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert bridge.status == "canary"
        assert bridge.ab_experiments_running == 1
        assert bridge.current_experiments == 1

    # Promote canary to active so propagation can happen
    await promote_canary(None, bridge_id)

    await propagate_winning_variant(None, exp_id, winner_id)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert bridge.last_propagated_at is not None
        kbs = (await session.execute(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
            )
        )).scalars().all()
        assert len(kbs) == 1
        assert kbs[0].propagation_active is True
        entries = (await session.execute(
            select(CrossBotExperimentEntry).where(CrossBotExperimentEntry.experiment_id == exp_id)
        )).scalars().all()
        assert any(e.assignment_type == "propagated" for e in entries)


@pytest.mark.asyncio
async def test_pause_drains_bridge(db_ctx):
    from src.father.selfimprove.cross_template_experiment import (
        pause_experiment_with_bridges,
        start_experiment_with_bridges,
    )
    sm = db_ctx
    async with sm() as session:
        exp = _make_experiment(session, exp_id=2)
        bridge = _make_bridge(session, bridge_id=2, status="paused")
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id

    await start_experiment_with_bridges(None, exp_id)

    # Simulate an in-flight canary entry (no outcome yet)
    async with sm() as session:
        session.add(CrossBotExperimentEntry(
            experiment_id=exp_id,
            crossbot_kb_entry_id=1,
            variant_id=10,
            bridge_id=bridge_id,
            template="tpl_b",
            assignment_type="canary",
            outcome_status=None,
        ))
        await session.commit()

    await pause_experiment_with_bridges(None, exp_id)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert bridge.status == "paused"


@pytest.mark.asyncio
async def test_retract_propagated_variant(db_ctx):
    from src.father.selfimprove.cross_template_experiment import (
        propagate_winning_variant,
        retract_propagated_variant,
    )
    sm = db_ctx
    async with sm() as session:
        exp = _make_experiment(session, exp_id=3)
        bridge = _make_bridge(session, bridge_id=3, status="active")
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id

    async with sm() as session:
        variants = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
        )).scalars().all()
        winner_id = next(v.id for v in variants if not v.is_control)

    await propagate_winning_variant(None, exp_id, winner_id)
    result = await retract_propagated_variant(None, exp_id, bridge_id, "test_retract")
    assert result["status"] == "retracted"
    assert result["retracted_count"] >= 1

    async with sm() as session:
        kbs = (await session.execute(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
            )
        )).scalars().all()
        assert all(kb.propagation_active is False for kb in kbs)


@pytest.mark.asyncio
async def test_version_conflict_pauses_experiment_and_bridge(db_ctx):
    from src.father.selfimprove.cross_template_scheduler import cron_cross_template_version_check
    sm = db_ctx
    async with sm() as session:
        exp = _make_experiment(session, exp_id=4)
        bridge = _make_bridge(session, bridge_id=4, status="active")
        # Create a mismatch: bump KB source_template_version so bridge version is stale
        session.add(CrossBotKBEntry(
            template="tpl_a",  # source template
            question_hash="h1",
            question_text="q",
            answer_text="a",
            intent="x",
            language="sr",
            source_bot_id="b1",
            source_template_version="2.0",  # newer than bridge "1.0"
            propagation_active=True,
        ))
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id

    # Pass a truthy db_cfg object (cron checks `if not db_cfg: return`)
    class DummyCfg:
        pass
    app = {"db_cfg": DummyCfg()}
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("CROSS_TEMPLATE_EXPERIMENTS", "true")
        await cron_cross_template_version_check(app)

    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert exp.status == "paused"
        assert exp.pause_reason is not None
        assert bridge.status == "paused"
