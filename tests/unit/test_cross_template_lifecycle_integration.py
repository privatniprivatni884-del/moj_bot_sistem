"""Integration tests for cross-template experiment lifecycle hooks (SI-5 v2-4 §3.3, §5, §11.2, §11.3).

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

import asyncio
import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from src.models.father import (
    BotRegistry,
    CrossBotExperimentEntry,
    CrossBotKBEntry,
    CrossTemplateBridge,
    CrossTemplateBridgeLog,
    Experiment,
    ExperimentVariant,
)


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all father tables for SQLite compatibility."""
    from src.models.base import Base
    from src.models.father import (
        BotRegistry,
        CrossBotExperimentEntry,
        CrossBotKBEntry,
        CrossTemplateBridge,
        CrossTemplateBridgeLog,
        Experiment,
        ExperimentVariant,
    )
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('father.'):
            Base.metadata.tables[key].schema = None
    for model in [BotRegistry, Experiment, ExperimentVariant, CrossTemplateBridge,
                  CrossBotExperimentEntry, CrossBotKBEntry, CrossTemplateBridgeLog]:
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
def _bind_sessionmaker(sm, monkeypatch):
    """Bind sessionmaker to test database for modules that use get_sessionmaker."""
    # Patch where get_sessionmaker is USED (the _get_sessionmaker function in each module)
    monkeypatch.setattr("src.father.selfimprove.cross_template_experiment._get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.cross_template._get_sessionmaker", lambda _cfg: sm)


async def _create_bot_registry(sm, bot_id: str, template: str):
    from src.models.father import BotRegistry
    async with sm() as session:
        bot = BotRegistry(
            bot_id=bot_id, token_encrypted="test", owner_telegram_id=12345,
            template=template, status="active", is_active=True,
        )
        session.add(bot)
        await session.commit()


async def _create_experiment_with_variants(sm, exp_id: int, template: str, target_templates: list[str], variant_names: list[str]):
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


async def _create_bridge(sm, bridge_id: int, source: str, target: str, status: str = "paused", canary_pct: float = 0.1, max_concurrent: int = 3, current: int = 0):
    async with sm() as session:
        bridge = CrossTemplateBridge(
            id=bridge_id, source_template=source, target_template=target,
            industry_category="test", similarity_score=0.9, status=status,
            canary_percentage=canary_pct, max_concurrent_experiments=max_concurrent,
            current_experiments=current, source_template_version="v1", target_template_version="v1",
        )
        session.add(bridge)
        await session.commit()
        return bridge


# ============================================================
# SLICE 1: start_experiment_with_bridges
# ============================================================

@pytest.mark.asyncio
async def test_start_experiment_happy_path(sm, db_cfg):
    """Happy path: bridge exists, capacity OK, sets canary% and activates."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused", canary_pct=0.0, max_concurrent=3, current=0)

    await start_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "canary"
        assert bridge.canary_percentage == 0.1
        assert bridge.ab_experiments_running == 1
        assert bridge.current_experiments == 1


@pytest.mark.asyncio
async def test_start_experiment_capacity_exceeded(sm, db_cfg):
    """Bridge at max_concurrent_experiments -> skip canary, log warning."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    # Bridge at capacity (current == max)
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused", canary_pct=0.0, max_concurrent=1, current=1)

    await start_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        # Bridge should remain paused, not activated
        assert bridge.status == "paused"
        assert bridge.ab_experiments_running == 0
        assert bridge.current_experiments == 1


@pytest.mark.asyncio
async def test_start_experiment_no_matching_bridge(sm, db_cfg):
    """No bridge for target_templates -> no-op."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    # No bridge created

    await start_experiment_with_bridges(db_cfg, 1)

    # Should not crash, just return early


@pytest.mark.asyncio
async def test_start_experiment_not_cross_template(sm, db_cfg):
    """Experiment not cross_template_enabled -> no-op."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    async with sm() as session:
        exp = Experiment(id=1, name="exp-1", template="frizer", status="running",
                         variant_type="ab", cross_template_enabled=False,
                         target_templates=["kozmeticki_salon"],
                         traffic_allocation={"control": "A", "variants": ["B"]}, holdout_percentage=0.0)
        session.add(exp)
        v = ExperimentVariant(experiment_id=1, name="A", config={}, weight=1.0, is_control=True)
        session.add(v)
        await session.commit()

    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused")

    await start_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"  # unchanged


# ============================================================
# SLICE 2: pause_experiment_with_bridges
# ============================================================

@pytest.mark.asyncio
async def test_pause_experiment_happy_path(sm, db_cfg):
    """Happy path: bridge in canary -> draining -> drain -> paused."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.5)

    await pause_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"


@pytest.mark.asyncio
async def test_pause_experiment_drain_timeout(sm, db_cfg):
    """In-flight entries don't complete -> timeout warning, still pauses."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.5)

    # Add in-flight entry that never completes
    async with sm() as session:
        session.add(CrossBotExperimentEntry(
            experiment_id=1, variant_id=1, bridge_id=1, template="kozmeticki_salon",
            assignment_type="canary", bucket="b1:u1", outcome_status=None,
        ))
        await session.commit()

    await pause_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"  # still pauses after timeout


@pytest.mark.asyncio
async def test_pause_experiment_no_bridge(sm, db_cfg):
    """No matching bridge -> no-op."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    # No bridge

    await pause_experiment_with_bridges(db_cfg, 1)
    # Should not crash


@pytest.mark.asyncio
async def test_pause_experiment_active_bridge(sm, db_cfg):
    """Bridge in 'active' status -> also drains to paused."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active", canary_pct=0.0)

    await pause_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"


# ============================================================
# SLICE 3: resume_experiment_with_bridges
# ============================================================

@pytest.mark.asyncio
async def test_resume_experiment_happy_path(sm, db_cfg):
    """Happy path: bridge paused -> canary."""
    from src.father.selfimprove.cross_template_experiment import resume_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused")

    await resume_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "canary"


@pytest.mark.asyncio
async def test_resume_experiment_no_bridge(sm, db_cfg):
    """No matching bridge -> no-op."""
    from src.father.selfimprove.cross_template_experiment import resume_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    # No bridge

    await resume_experiment_with_bridges(db_cfg, 1)
    # Should not crash


# ============================================================
# SLICE 4: propagate_winning_variant
# ============================================================

@pytest.mark.asyncio
async def test_propagate_winning_variant_happy_path(sm, db_cfg):
    """Happy path: creates KB entry + experiment entry, updates bridge."""
    from src.father.selfimprove.cross_template_experiment import propagate_winning_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")

    # Need winner variant
    async with sm() as session:
        variant = await session.scalar(select(ExperimentVariant).where(ExperimentVariant.experiment_id == 1, ExperimentVariant.name == "B"))
        winner_id = variant.id

    await propagate_winning_variant(db_cfg, 1, winner_id)

    async with sm() as session:
        # Check KB entry created
        kb = await session.scalar(select(CrossBotKBEntry).where(CrossBotKBEntry.experiment_id == 1))
        assert kb is not None
        assert kb.template == "kozmeticki_salon"
        assert kb.propagation_active is True
        assert kb.cross_template_source is True

        # Check experiment entry
        entry = await session.scalar(select(CrossBotExperimentEntry).where(CrossBotExperimentEntry.experiment_id == 1))
        assert entry is not None
        assert entry.assignment_type == "propagated"
        assert entry.bridge_id == 1
        assert entry.template == "kozmeticki_salon"

        # Check bridge updated
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.last_propagated_at is not None
        assert bridge.status == "paused"
        assert bridge.ab_experiments_running == 0
        assert bridge.current_experiments == 0


@pytest.mark.asyncio
async def test_propagate_winning_variant_updates_existing_kb(sm, db_cfg):
    """Existing KB entry for same experiment -> updates instead of creating new."""
    from src.father.selfimprove.cross_template_experiment import propagate_winning_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")

    # Pre-create KB entry
    async with sm() as session:
        kb = CrossBotKBEntry(
            template="kozmeticki_salon", question_hash="old", question_text="old",
            answer_text="old answer", intent="cross_template_bridge",
            language="sr", source_bot_id="frizer", template_version="v1",
            cross_template_source=True, propagation_active=True, experiment_id=1,
            source_template_version="v1", target_template_version="v1", confidence=0.9,
        )
        session.add(kb)
        await session.commit()
        kb_id = kb.id

    async with sm() as session:
        variant = await session.scalar(select(ExperimentVariant).where(ExperimentVariant.experiment_id == 1, ExperimentVariant.name == "B"))
        winner_id = variant.id

    await propagate_winning_variant(db_cfg, 1, winner_id)

    async with sm() as session:
        # Should update existing, not create new
        kbs = await session.execute(select(CrossBotKBEntry).where(CrossBotKBEntry.experiment_id == 1))
        assert len(kbs.scalars().all()) == 1
        kb = await session.get(CrossBotKBEntry, kb_id)
        assert kb.answer_text == "ans-B"  # updated from variant config


@pytest.mark.asyncio
async def test_propagate_multiple_targets(sm, db_cfg):
    """Multiple target templates -> creates KB for each."""
    from src.father.selfimprove.cross_template_experiment import propagate_winning_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon", "spa_centar"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")
    await _create_bridge(sm, 2, "frizer", "spa_centar", status="active")

    async with sm() as session:
        variant = await session.scalar(select(ExperimentVariant).where(ExperimentVariant.experiment_id == 1, ExperimentVariant.name == "B"))
        winner_id = variant.id

    await propagate_winning_variant(db_cfg, 1, winner_id)

    async with sm() as session:
        kbs = await session.execute(select(CrossBotKBEntry).where(CrossBotKBEntry.experiment_id == 1))
        assert len(kbs.scalars().all()) == 2
        templates = {kb.template for kb in kbs.scalars().all()}
        assert templates == {"kozmeticki_salon", "spa_centar"}


# ============================================================
# SLICE 5: conclude_experiment_with_bridges (calls propagate)
# ============================================================

@pytest.mark.asyncio
async def test_conclude_experiment_calls_propagate(sm, db_cfg):
    """conclude_experiment_with_bridges calls propagate_winning_variant."""
    from src.father.selfimprove.cross_template_experiment import conclude_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")

    async with sm() as session:
        variant = await session.scalar(select(ExperimentVariant).where(ExperimentVariant.experiment_id == 1, ExperimentVariant.name == "B"))
        winner_id = variant.id

    await conclude_experiment_with_bridges(db_cfg, 1, winner_id)

    async with sm() as session:
        kb = await session.scalar(select(CrossBotKBEntry).where(CrossBotKBEntry.experiment_id == 1))
        assert kb is not None
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"


# ============================================================
# SLICE 6: retract_propagated_variant
# ============================================================

@pytest.mark.asyncio
async def test_retract_propagated_variant_happy_path(sm, db_cfg):
    """Happy path: deactivates KB, creates bridge log, returns counts."""
    from src.father.selfimprove.cross_template_experiment import retract_propagated_variant, propagate_winning_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")

    async with sm() as session:
        variant = await session.scalar(select(ExperimentVariant).where(ExperimentVariant.experiment_id == 1, ExperimentVariant.name == "B"))
        winner_id = variant.id

    await propagate_winning_variant(db_cfg, 1, winner_id)

    result = await retract_propagated_variant(db_cfg, 1, 1, "test_reason")

    assert result["status"] == "retracted"
    assert result["bridge_id"] == 1
    assert result["target_template"] == "kozmeticki_salon"
    assert result["retracted_count"] == 1

    async with sm() as session:
        kb = await session.scalar(select(CrossBotKBEntry).where(CrossBotKBEntry.experiment_id == 1))
        assert kb.propagation_active is False
        assert "retracted_at" in kb.confidence_breakdown
        assert kb.confidence_breakdown["retraction_reason"] == "test_reason"

        log = await session.scalar(select(CrossTemplateBridgeLog).where(CrossTemplateBridgeLog.bridge_id == 1))
        assert log is not None
        assert log.action == "variant_retracted"
        assert log.log_metadata["retracted_count"] == 1


@pytest.mark.asyncio
async def test_retract_bridge_not_found(sm, db_cfg):
    """Bridge not found -> raises ValueError."""
    from src.father.selfimprove.cross_template_experiment import retract_propagated_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])

    with pytest.raises(ValueError, match="Bridge 999 not found"):
        await retract_propagated_variant(db_cfg, 1, 999)


@pytest.mark.asyncio
async def test_retract_experiment_not_cross_template(sm, db_cfg):
    """Experiment not cross-template -> raises ValueError."""
    from src.father.selfimprove.cross_template_experiment import retract_propagated_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    async with sm() as session:
        exp = Experiment(id=1, name="exp-1", template="frizer", status="running",
                         variant_type="ab", cross_template_enabled=False,
                         target_templates=["kozmeticki_salon"],
                         traffic_allocation={"control": "A", "variants": ["B"]}, holdout_percentage=0.0)
        session.add(exp)
        v = ExperimentVariant(experiment_id=1, name="A", config={}, weight=1.0, is_control=True)
        session.add(v)
        await session.commit()

    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")

    with pytest.raises(ValueError, match="Experiment not cross-template enabled"):
        await retract_propagated_variant(db_cfg, 1, 1)


@pytest.mark.asyncio
async def test_retract_no_propagated_entries(sm, db_cfg):
    """No propagated entries -> returns 0 retracted."""
    from src.father.selfimprove.cross_template_experiment import retract_propagated_variant

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active")
    # Don't propagate first

    result = await retract_propagated_variant(db_cfg, 1, 1, "test")
    assert result["retracted_count"] == 0


# ============================================================
# SLICE 7: capacity exceeded (start_experiment)
# ============================================================

@pytest.mark.asyncio
async def test_start_experiment_capacity_exceeded_warning(sm, db_cfg, caplog):
    """Bridge at capacity -> logs warning, skips canary."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused", max_concurrent=1, current=1)

    await start_experiment_with_bridges(db_cfg, 1)

    assert "at capacity" in caplog.text
    assert "skipping canary" in caplog.text


# ============================================================
# SLICE 8: drain timeout (pause_experiment)
# ============================================================

@pytest.mark.asyncio
async def test_pause_drain_timeout_logs_warning(sm, db_cfg, caplog):
    """In-flight drain times out -> logs warning, still pauses."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary")

    # Add in-flight entry
    async with sm() as session:
        session.add(CrossBotExperimentEntry(
            experiment_id=1, variant_id=1, bridge_id=1, template="kozmeticki_salon",
            assignment_type="canary", bucket="b1:u1", outcome_status=None,
        ))
        await session.commit()

    await pause_experiment_with_bridges(db_cfg, 1)

    assert "drain timeout" in caplog.text.lower()


# ============================================================
# SLICE 9: promote_canary (from cross_template.py)
# ============================================================

@pytest.mark.asyncio
async def test_promote_canary_to_active(sm, db_cfg):
    """Manual promotion: canary -> active."""
    from src.father.selfimprove.cross_template import promote_canary

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.5)

    result = await promote_canary(db_cfg, 1)

    assert result["status"] == "promoted"
    assert result["bridge_id"] == 1
    assert result["old_status"] == "canary"
    assert result["new_status"] == "active"

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "active"
        assert bridge.canary_percentage == 0.0


# ============================================================
# SLICE 10: concurrent experiments on same bridge
# ============================================================

@pytest.mark.asyncio
async def test_concurrent_experiments_on_same_bridge(sm, db_cfg):
    """Two experiments on same bridge -> counters increment/decrement correctly."""
    from src.father.selfimprove.cross_template_experiment import (
        start_experiment_with_bridges, pause_experiment_with_bridges,
        propagate_winning_variant, conclude_experiment_with_bridges,
    )

    await _create_bot_registry(sm, "bot1", "frizer")
    # Exp 1
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    # Exp 2
    await _create_experiment_with_variants(sm, 2, "frizer", ["kozmeticki_salon"], ["C", "D"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused", max_concurrent=3, current=0)

    # Start exp 1
    await start_experiment_with_bridges(db_cfg, 1)
    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.current_experiments == 1
        assert bridge.ab_experiments_running == 1

    # Start exp 2
    await start_experiment_with_bridges(db_cfg, 2)
    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.current_experiments == 2
        assert bridge.ab_experiments_running == 2

    # Pause exp 1
    await pause_experiment_with_bridges(db_cfg, 1)
    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.current_experiments == 1
        assert bridge.ab_experiments_running == 1
        # Bridge should still be canary (exp 2 still running)

    # Conclude exp 2
    async with sm() as session:
        variant = await session.scalar(select(ExperimentVariant).where(ExperimentVariant.experiment_id == 2, ExperimentVariant.name == "D"))
        winner_id = variant.id
    await conclude_experiment_with_bridges(db_cfg, 2, winner_id)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.current_experiments == 0
        assert bridge.ab_experiments_running == 0
        assert bridge.status == "paused"  # both done