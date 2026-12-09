"""Integration tests for cross-template experiment lifecycle hooks (SI-5 v2-4 §3.3, §5, §11.2, §11.3).

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from src.models.base import Base


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


# STRIP ALL SCHEMAS AT MODULE LOAD TIME - before any model imports
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Import models AFTER schema stripping
# ruff: noqa: E402
from src.models.father import (
    BotRegistry,
    CrossBotExperimentEntry,
    CrossBotKBEntry,
    CrossTemplateBridge,
    CrossTemplateBridgeLog,
    Experiment,
    ExperimentVariant,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Experiment, ExperimentVariant, CrossTemplateBridge,
              CrossBotExperimentEntry, CrossBotKBEntry, CrossTemplateBridgeLog,
              BotRegistry]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    from src.models.father import FATHER_SCHEMA
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _env_flag(monkeypatch):
    monkeypatch.setenv("CROSS_TEMPLATE_EXPERIMENTS", "true")


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all father tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('father.'):
            Base.metadata.tables[key].schema = None
    for model in [Experiment, ExperimentVariant, CrossTemplateBridge,
                  CrossBotExperimentEntry, CrossBotKBEntry, CrossTemplateBridgeLog,
                  BotRegistry]:
        if hasattr(model, '__table__'):
            model.__table__.schema = None


@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    """Bind sessionmaker to test database for modules that use get_sessionmaker."""
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)


# Helper functions
async def _create_bot_registry(sm, bot_id: str, template: str):
    from src.models.father import BotRegistry
    async with sm() as session:
        bot = BotRegistry(
            bot_id=bot_id, token_encrypted="test", owner_telegram_id=12345,
            template=template, status="active", is_active=True,
            cross_template_enabled=True,
        )
        session.add(bot)
        await session.commit()


async def _create_experiment_with_variants(sm, exp_id: int, template: str, target_templates: list[str], variant_names: list[str]):
    from src.models.father import Experiment, ExperimentVariant
    async with sm() as session:
        exp = Experiment(
            id=exp_id, name=f"exp-{exp_id}", template=template, status="running",
            variant_type="ab", cross_template_enabled=True, source_template=template,
            target_templates=target_templates,
            traffic_allocation={"control": variant_names[0], "variants": variant_names[1:], "canary": 0.1},
            holdout_percentage=0.0,
        )
        session.add(exp)
        await session.flush()
        for i, name in enumerate(variant_names):
            v = ExperimentVariant(
                experiment_id=exp_id, name=name, config={"answer": f"ans-{name}"},
                weight=1.0 / len(variant_names), is_control=(i == 0),
            )
            session.add(v)
        await session.commit()
        return exp


async def _create_bridge(sm, bridge_id: int, source: str, target: str, status: str = "paused", canary_pct: float = 0.1,
                         source_template_version: str = "v1", target_template_version: str = "v1",
                         max_concurrent: int = 3, current: int = 0):
    from src.models.father import CrossTemplateBridge
    async with sm() as session:
        bridge = CrossTemplateBridge(
            id=bridge_id, source_template=source, target_template=target,
            industry_category="test", similarity_score=0.9, status=status,
            canary_percentage=canary_pct, max_concurrent_experiments=max_concurrent,
            current_experiments=current, source_template_version=source_template_version,
            target_template_version=target_template_version,
            ab_experiments_running=0,
        )
        session.add(bridge)
        await session.commit()
        return bridge


async def _get_variant(sm, exp_id: int, name: str):
    from src.models.father import ExperimentVariant
    async with sm() as session:
        return (await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp_id,
                ExperimentVariant.name == name
            )
        )).scalar_one()


# ============================================================
# SLICE 1: start_experiment_with_bridges
# ============================================================

@pytest.mark.asyncio
async def test_start_experiment_with_bridges_activates_canary(sm, db_cfg):
    """start_experiment_with_bridges should activate canary for matching paused bridges."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused", canary_pct=0.0)

    await start_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "canary"
        assert bridge.canary_percentage == 0.1
        assert bridge.ab_experiments_running == 1
        assert bridge.current_experiments == 1


@pytest.mark.asyncio
async def test_start_experiment_with_bridges_skips_non_matching(sm, db_cfg):
    """Should only activate bridges for target templates in experiment."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused")
    await _create_bridge(sm, 2, "frizer", "masaza", status="paused")  # Not in target_templates

    await start_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge1 = await session.get(CrossTemplateBridge, 1)
        bridge2 = await session.get(CrossTemplateBridge, 2)
        assert bridge1.status == "canary"
        assert bridge2.status == "paused"  # Not affected


# ============================================================
# SLICE 2: pause_experiment_with_bridges
# ============================================================

@pytest.mark.asyncio
async def test_pause_experiment_with_bridges_drains_and_pauses(sm, db_cfg):
    """pause_experiment_with_bridges should set bridges to draining, wait, then pause."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary")

    await pause_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"


@pytest.mark.asyncio
async def test_pause_experiment_decrements_counters(sm, db_cfg):
    """pause_experiment_with_bridges should decrement experiment counters."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary")

    # Start experiment first to increment counters
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges
    await start_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.ab_experiments_running == 1
        assert bridge.current_experiments == 1

    await pause_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.ab_experiments_running == 0
        assert bridge.current_experiments == 0


# ============================================================
# SLICE 3: resume_experiment_with_bridges
# ============================================================

@pytest.mark.asyncio
async def test_resume_experiment_with_bridges_resumes_canary(sm, db_cfg):
    """resume_experiment_with_bridges should set paused bridges to canary."""
    from src.father.selfimprove.cross_template_experiment import resume_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused")

    await resume_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "canary"
        assert bridge.ab_experiments_running == 1
        assert bridge.current_experiments == 1


# ============================================================
# SLICE 4: conclude_experiment_with_bridges
# ============================================================

@pytest.mark.asyncio
async def test_conclude_experiment_with_bridges_calls_propagate(sm, db_cfg):
    """conclude_experiment_with_bridges should call propagate_winning_variant."""
    from src.father.selfimprove.cross_template_experiment import conclude_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")

    variant_b = await _get_variant(sm, 1, "B")
    await conclude_experiment_with_bridges(db_cfg, 1, variant_b.id)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"
        assert bridge.last_propagated_at is not None


# ============================================================
# SLICE 5: propagate_winning_variant
# ============================================================

@pytest.mark.asyncio
async def test_propagate_winning_variant_creates_kb_entries(sm, db_cfg):
    """propagate_winning_variant should create KB entries and experiment entries for active bridges."""
    from src.father.selfimprove.cross_template_experiment import propagate_winning_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         source_template_version="v1", target_template_version="v2")

    variant_b = await _get_variant(sm, 1, "B")
    await propagate_winning_variant(db_cfg, 1, variant_b.id)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.last_propagated_at is not None
        assert bridge.ab_experiments_running == 0
        assert bridge.current_experiments == 0
        assert bridge.status == "paused"  # Paused when counters reach 0

        # Check KB entry was created
        kb_entries = (await session.execute(
            select(CrossBotKBEntry).where(CrossBotKBEntry.experiment_id == 1)
        )).scalars().all()
        assert len(kb_entries) == 1
        kb = kb_entries[0]
        assert kb.cross_template_source is True
        assert kb.propagation_active is True
        assert kb.experiment_id == 1
        assert kb.confidence == 0.9
        assert kb.source_template_version == "v1"
        assert kb.target_template_version == "v2"

        # Check experiment entry was created
        exp_entries = (await session.execute(
            select(CrossBotExperimentEntry).where(CrossBotExperimentEntry.experiment_id == 1)
        )).scalars().all()
        assert len(exp_entries) == 1
        exp_entry = exp_entries[0]
        assert exp_entry.assignment_type == "propagated"
        assert exp_entry.bridge_id == 1
        assert exp_entry.template == "kozmeticki_salon"
        assert exp_entry.variant_id == variant_b.id


@pytest.mark.asyncio
async def test_propagate_winning_variant_skips_non_cross_template(sm, db_cfg):
    """When cross_template_enabled=False, should early-return."""
    from src.father.selfimprove.cross_template_experiment import propagate_winning_variant
    from src.models.father import Experiment

    await _create_bot_registry(sm, "bot1", "frizer")
    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="src", variant_type="price",
            status="running", cross_template_enabled=False
        )
        session.add(exp)
        await session.commit()

    result = await propagate_winning_variant(db_cfg, 1, 1)
    assert result is None


# ============================================================
# SLICE 6: retract_propagated_variant
# ============================================================

@pytest.mark.asyncio
async def test_retract_propagated_variant_returns_counts(sm, db_cfg):
    """retract_propagated_variant should return a dict with retracted info."""
    from src.father.selfimprove.cross_template_experiment import (
        propagate_winning_variant,
        retract_propagated_variant,
    )

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")

    variant_b = await _get_variant(sm, 1, "B")
    await propagate_winning_variant(db_cfg, 1, variant_b.id)

    result = await retract_propagated_variant(db_cfg, 1, 1, "test")
    assert result["status"] == "retracted"
    assert result["retracted_count"] == 1
    assert result["bridge_id"] == 1
    assert result["target_template"] == "kozmeticki_salon"

    # Verify KB entry was deactivated
    async with sm() as session:
        kb_entries = (await session.execute(
            select(CrossBotKBEntry).where(CrossBotKBEntry.experiment_id == 1)
        )).scalars().all()
        assert len(kb_entries) == 1
        entry = kb_entries[0]
        assert entry.propagation_active is False
        assert "retracted_at" in entry.confidence_breakdown
        assert entry.confidence_breakdown["retraction_reason"] == "test"


# ============================================================
# SLICE 7: _drain_bridge_in_flight
# ============================================================

@pytest.mark.asyncio
async def test_drain_bridge_in_flight_exits_immediately(sm, db_cfg):
    """_drain_bridge_in_flight should exit immediately when no in-flight entries."""
    from src.father.selfimprove.cross_template_experiment import _drain_bridge_in_flight

    # No in-flight entries for bridge 1 - should return immediately
    await _drain_bridge_in_flight(1, db_cfg, timeout_seconds=30)
    # If we get here without timeout, test passes


# ============================================================
# SLICE 8: Non-cross-template experiments
# ============================================================

@pytest.mark.asyncio
async def test_start_experiment_non_cross_template_noop(sm, db_cfg):
    """start_experiment_with_bridges should noop for non-cross-template experiments."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges
    from src.models.father import Experiment

    await _create_bot_registry(sm, "bot1", "frizer")
    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="frizer", variant_type="price",
            status="running", cross_template_enabled=False,
            target_templates=[]
        )
        session.add(exp)
        await session.commit()

    await start_experiment_with_bridges(db_cfg, 1)

    # Should not create any bridge activity
    async with sm() as session:
        bridges = (await session.execute(
            select(CrossTemplateBridge)
        )).scalars().all()
        assert len(bridges) == 0


@pytest.mark.asyncio
async def test_pause_experiment_non_cross_template_noop(sm, db_cfg):
    """pause_experiment_with_bridges should noop for non-cross-template experiments."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges
    from src.models.father import Experiment

    await _create_bot_registry(sm, "bot1", "frizer")
    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="frizer", variant_type="price",
            status="running", cross_template_enabled=False
        )
        session.add(exp)
        await session.commit()

    await pause_experiment_with_bridges(db_cfg, 1)

    # Should not affect any bridges
    async with sm() as session:
        bridges = (await session.execute(
            select(CrossTemplateBridge)
        )).scalars().all()
        assert len(bridges) == 0


# ============================================================
# SLICE 9: Capacity limits
# ============================================================

@pytest.mark.asyncio
async def test_start_experiment_capacity_exceeded(sm, db_cfg):
    """Bridge at capacity should not be activated."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused",
                         canary_pct=0.1, max_concurrent=0, current=0)

    await start_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"  # Should not activate due to capacity
