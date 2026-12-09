"""Integration tests for cross-template scheduler crons (SI-5 v2-4 §11.4, §11.5).

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

import pytest
from datetime import datetime, timezone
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
    """Strip schema from all father tables for SQLite compatibility (runs at module load)."""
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


async def _create_bridge(sm, bridge_id: int, source: str, target: str, status: str = "active", 
                         canary_pct: float = 0.1, guardrail_enabled: bool = True,
                         guardrail_cost_multiplier: float = 2.0, guardrail_outcome_p_threshold: float = 0.05,
                         source_template_version: str = "v1", target_template_version: str = "v1"):
    from src.models.father import CrossTemplateBridge
    async with sm() as session:
        bridge = CrossTemplateBridge(
            id=bridge_id, source_template=source, target_template=target,
            industry_category="test", similarity_score=0.9, status=status,
            canary_percentage=canary_pct, max_concurrent_experiments=3,
            current_experiments=1, source_template_version=source_template_version, 
            target_template_version=target_template_version,
            guardrail_enabled=guardrail_enabled,
            guardrail_cost_multiplier=guardrail_cost_multiplier,
            guardrail_outcome_p_threshold=guardrail_outcome_p_threshold,
            ab_experiments_running=1,
        )
        session.add(bridge)
        await session.commit()
        return bridge


async def _create_cross_template_entries(sm, exp_id: int, variant_id: int, template: str, 
                                         assignment_type: str, bridge_id: int = 1,
                                         cost: float = 0.01, success: bool = True):
    """Create CrossBotExperimentEntry records with cost/success data for guardrails.
    
    Sets outcome_measured_at and created_at to now (within last hour window).
    Also adds control variant cost log if this is a treatment variant.
    """
    from src.models.father import CrossBotExperimentEntry, AiCostLog, ExperimentVariant
    now = datetime.now(timezone.utc)
    async with sm() as session:
        entry = CrossBotExperimentEntry(
            experiment_id=exp_id,
            variant_id=variant_id,
            bridge_id=bridge_id,
            template=template,
            assignment_type=assignment_type,
            bucket=f"v{exp_id}:{variant_id}",
            outcome_status="measured",
            outcome_measured_at=now,
        )
        session.add(entry)
        await session.flush()
        
        # Add cost log for guardrail evaluation (created_at in last hour)
        cost_log = AiCostLog(
            experiment_id=exp_id,
            experiment_variant_id=variant_id,
            cost=cost,
            input_tokens=100,
            output_tokens=100,
            success=success,
            duration_ms=100,
            created_at=now,
        )
        session.add(cost_log)
        
        # Also add small control variant cost log (0.01) for guardrail calculation
        control_variant = await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp_id,
                ExperimentVariant.is_control.is_(True)
            )
        )
        control_variant = control_variant.scalars().first()
        if control_variant and control_variant.id != variant_id:
            control_cost_log = AiCostLog(
                experiment_id=exp_id,
                experiment_variant_id=control_variant.id,
                cost=0.01,
                input_tokens=100,
                output_tokens=100,
                success=True,
                duration_ms=100,
                created_at=now,
            )
            session.add(control_cost_log)
        
        await session.commit()


async def _get_variant(sm, exp_id: int, name: str):
    """Get variant by experiment id and name."""
    from src.models.father import ExperimentVariant
    async with sm() as session:
        return (await session.execute(
            select(ExperimentVariant).where(
                ExperimentVariant.experiment_id == exp_id,
                ExperimentVariant.name == name
            )
        )).scalar_one()


# ============================================================
# SLICE 1: cron_bridge_guardrails - Cost Guardrail
# ============================================================

@pytest.mark.asyncio
async def test_cron_bridge_guardrails_cost_breach_pauses_bridge(sm, db_cfg):
    """Bridge paused when cost exceeds multiplier threshold."""
    from src.father.selfimprove.cross_template_scheduler import cron_bridge_guardrails

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         guardrail_enabled=True, guardrail_cost_multiplier=2.0)
    
    variant_a = await _get_variant(sm, 1, "A")
    variant_b = await _get_variant(sm, 1, "B")
    
    # Control variant A: low cost (0.01)
    await _create_cross_template_entries(sm, 1, variant_a.id, "kozmeticki_salon", "canary", cost=0.01, success=True)
    # Treatment variant B: high cost (0.05) - bridge cost = 0.05, control = 0.01
    # 0.05 > 2.0 * 0.01 = 0.02 -> breach!
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", cost=0.05, success=True)

    await cron_bridge_guardrails({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"
        assert "cost_guardrail" in bridge.guardrail_pause_reason or "bridge_cost_threshold" in bridge.guardrail_pause_reason


@pytest.mark.asyncio
async def test_cron_bridge_guardrails_cost_within_threshold_no_pause(sm, db_cfg):
    """Bridge NOT paused when cost within multiplier threshold."""
    from src.father.selfimprove.cross_template_scheduler import cron_bridge_guardrails

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         guardrail_enabled=True, guardrail_cost_multiplier=2.0)
    
    variant_a = await _get_variant(sm, 1, "A")
    variant_b = await _get_variant(sm, 1, "B")
    
    # Cost within threshold: treatment 0.02, control 0.01 -> ratio 2.0 (at threshold)
    await _create_cross_template_entries(sm, 1, variant_a.id, "kozmeticki_salon", "canary", cost=0.01, success=True)
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", cost=0.015, success=True)

    await cron_bridge_guardrails({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "active"
        assert bridge.guardrail_pause_reason is None


# ============================================================
# SLICE 2: cron_bridge_guardrails - Disabled/Canary Only
# ============================================================

@pytest.mark.asyncio
async def test_cron_bridge_guardrails_disabled_no_pause(sm, db_cfg):
    """Guardrail disabled -> no pause even with high cost."""
    from src.father.selfimprove.cross_template_scheduler import cron_bridge_guardrails

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         guardrail_enabled=False, guardrail_cost_multiplier=1.0)  # Would breach if enabled
    
    variant_a = await _get_variant(sm, 1, "A")
    variant_b = await _get_variant(sm, 1, "B")
    
    # High cost that would breach
    await _create_cross_template_entries(sm, 1, variant_a.id, "kozmeticki_salon", "canary", cost=0.01, success=True)
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", cost=0.05, success=True)

    await cron_bridge_guardrails({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "active"


@pytest.mark.asyncio
async def test_cron_bridge_guardrails_canary_bridge_also_checked(sm, db_cfg):
    """Canary bridges also checked by guardrails."""
    from src.father.selfimprove.cross_template_scheduler import cron_bridge_guardrails

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary",
                         guardrail_enabled=True, guardrail_cost_multiplier=2.0)
    
    variant_a = await _get_variant(sm, 1, "A")
    variant_b = await _get_variant(sm, 1, "B")
    
    await _create_cross_template_entries(sm, 1, variant_a.id, "kozmeticki_salon", "canary", cost=0.01, success=True)
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", cost=0.05, success=True)

    await cron_bridge_guardrails({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"


# ============================================================
# SLICE 3: cron_bridge_guardrails - Multiple bridges
# ============================================================

@pytest.mark.asyncio
async def test_cron_bridge_guardrails_no_experiments_no_pause(sm, db_cfg):
    """Bridge with no experiments running -> not checked."""
    from src.father.selfimprove.cross_template_scheduler import cron_bridge_guardrails

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         guardrail_enabled=True, guardrail_cost_multiplier=2.0)
    
    # No experiment created, no entries

    await cron_bridge_guardrails({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "active"


@pytest.mark.asyncio
async def test_cron_bridge_guardrails_multiple_bridges_independent(sm, db_cfg):
    """Multiple bridges evaluated independently."""
    from src.father.selfimprove.cross_template_scheduler import cron_bridge_guardrails

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_experiment_with_variants(sm, 2, "frizer", ["masaza"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         guardrail_enabled=True, guardrail_cost_multiplier=2.0)
    await _create_bridge(sm, 2, "frizer", "masaza", status="active",
                         guardrail_enabled=True, guardrail_cost_multiplier=2.0)
    
    variant_b1 = await _get_variant(sm, 1, "B")
    variant_b2 = await _get_variant(sm, 2, "B")
    
    # Bridge 1: cost breach (0.05 > 2.0 * 0.01)
    await _create_cross_template_entries(sm, 1, variant_b1.id, "kozmeticki_salon", "canary", cost=0.01, success=True)
    await _create_cross_template_entries(sm, 1, variant_b1.id, "kozmeticki_salon", "canary", cost=0.05, success=True)
    # Bridge 2: within threshold (0.015 <= 2.0 * 0.01)
    await _create_cross_template_entries(sm, 2, variant_b2.id, "masaza", "canary", cost=0.01, success=True)
    await _create_cross_template_entries(sm, 2, variant_b2.id, "masaza", "canary", cost=0.015, success=True)

    await cron_bridge_guardrails({"db_cfg": db_cfg})

    async with sm() as session:
        bridge1 = await session.get(CrossTemplateBridge, 1)
        bridge2 = await session.get(CrossTemplateBridge, 2)
        assert bridge1.status == "paused"
        assert bridge2.status == "active"


# ============================================================
# SLICE 4: cron_cross_template_version_check
# ============================================================

@pytest.mark.asyncio
async def test_cron_version_check_conflict_pauses_experiment(sm, db_cfg):
    """Template version conflict pauses experiment and bridge."""
    from src.father.selfimprove.cross_template_scheduler import cron_cross_template_version_check

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         source_template_version="v1", target_template_version="v1")
    
    # Create KB entries with mismatched versions to trigger conflict
    from src.models.father import CrossBotKBEntry
    async with sm() as session:
        # Source template KB with version v1
        kb1 = CrossBotKBEntry(
            template="frizer",
            question_hash="q1",
            question_text="test",
            answer_text="ans",
            intent="test",
            language="sr",
            source_bot_id="bot1",
            template_version="v1",
            cross_template_source=False,
            source_template_version="v1",
            target_template_version="v1",
        )
        # Target template KB with version v2 (conflict!)
        kb2 = CrossBotKBEntry(
            template="kozmeticki_salon",
            question_hash="q1",
            question_text="test",
            answer_text="ans",
            intent="test",
            language="sr",
            source_bot_id="bot1",
            template_version="v2",
            cross_template_source=False,
            source_template_version="v1",
            target_template_version="v2",
        )
        session.add(kb1)
        session.add(kb2)
        await session.commit()

    await cron_cross_template_version_check({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        exp = await session.get(Experiment, 1)
        assert bridge.status == "paused"
        assert exp.status == "paused"
        assert "version_conflict" in bridge.guardrail_pause_reason
        assert "template_version_conflict" in exp.pause_reason


@pytest.mark.asyncio
async def test_cron_version_check_no_conflict_no_pause(sm, db_cfg):
    """No version conflict -> experiment and bridge stay active."""
    from src.father.selfimprove.cross_template_scheduler import cron_cross_template_version_check

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="active",
                         source_template_version="v1", target_template_version="v1")
    
    # Create KB entries with matching versions
    from src.models.father import CrossBotKBEntry
    async with sm() as session:
        kb1 = CrossBotKBEntry(
            template="frizer",
            question_hash="q1",
            question_text="test",
            answer_text="ans",
            intent="test",
            language="sr",
            source_bot_id="bot1",
            template_version="v1",
            cross_template_source=False,
            source_template_version="v1",
            target_template_version="v1",
        )
        kb2 = CrossBotKBEntry(
            template="kozmeticki_salon",
            question_hash="q1",
            question_text="test",
            answer_text="ans",
            intent="test",
            language="sr",
            source_bot_id="bot1",
            template_version="v1",
            cross_template_source=False,
            source_template_version="v1",
            target_template_version="v1",
        )
        session.add(kb1)
        session.add(kb2)
        await session.commit()

    await cron_cross_template_version_check({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        exp = await session.get(Experiment, 1)
        assert bridge.status == "active"
        assert exp.status == "running"


@pytest.mark.asyncio
async def test_cron_version_check_paused_bridge_skipped(sm, db_cfg):
    """Paused bridges are skipped by version check."""
    from src.father.selfimprove.cross_template_scheduler import cron_cross_template_version_check

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="paused",
                         source_template_version="v1", target_template_version="v2")
    
    # Create KB entries with mismatched versions
    from src.models.father import CrossBotKBEntry
    async with sm() as session:
        kb1 = CrossBotKBEntry(
            template="frizer", question_hash="q1", question_text="test", answer_text="ans",
            intent="test", language="sr", source_bot_id="bot1", template_version="v1",
            cross_template_source=False, source_template_version="v1", target_template_version="v1",
        )
        kb2 = CrossBotKBEntry(
            template="kozmeticki_salon", question_hash="q1", question_text="test", answer_text="ans",
            intent="test", language="sr", source_bot_id="bot1", template_version="v2",
            cross_template_source=False, source_template_version="v1", target_template_version="v2",
        )
        session.add(kb1)
        session.add(kb2)
        await session.commit()

    await cron_cross_template_version_check({"db_cfg": db_cfg})

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        # Should remain paused (not touched by version check)
        assert bridge.status == "paused"