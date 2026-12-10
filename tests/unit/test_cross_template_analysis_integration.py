"""Integration tests for cross-template result aggregation (SI-5 v2-4 §4).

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
    # Strip schema from father models used by source code
    import src.models.father as father_models
    for name in ["Experiment", "ExperimentVariant", "CrossTemplateBridge",
                 "CrossBotExperimentEntry", "CrossBotKBEntry", "CrossTemplateBridgeLog",
                 "BotRegistry"]:
        model = getattr(father_models, name)
        if hasattr(model, '__table__'):
            model.__table__.schema = None
            # Also patch fullname since it's cached at table creation
            model.__table__.fullname = model.__table__.name
            print(f"[FIXTURE] Stripped schema from {name}: schema={model.__table__.schema}, fullname={model.__table__.fullname}")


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


async def _create_bridge(sm, bridge_id: int, source: str, target: str, status: str = "canary", canary_pct: float = 0.1):
    from src.models.father import CrossTemplateBridge
    async with sm() as session:
        bridge = CrossTemplateBridge(
            id=bridge_id, source_template=source, target_template=target,
            industry_category="test", similarity_score=0.9, status=status,
            canary_percentage=canary_pct, max_concurrent_experiments=3,
            current_experiments=1, source_template_version="v1", target_template_version="v1",
        )
        session.add(bridge)
        await session.commit()
        return bridge


async def _create_cross_template_entries(sm, exp_id: int, variant_id: int, template: str, assignment_type: str, bridge_id: int = 1, outcome_status: str = "answered"):
    """Create CrossBotExperimentEntry records."""
    from src.models.father import CrossBotExperimentEntry
    async with sm() as session:
        entry = CrossBotExperimentEntry(
            experiment_id=exp_id,
            variant_id=variant_id,
            bridge_id=bridge_id,
            template=template,
            assignment_type=assignment_type,
            bucket=f"v{exp_id}:{variant_id}",
            outcome_status=outcome_status,
        )
        session.add(entry)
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
# SLICE 1: compute_cross_template_metrics (canary + propagated)
# ============================================================

@pytest.mark.asyncio
async def test_compute_cross_template_metrics_canary(sm, db_cfg):
    """Canary metrics computed per target template."""
    from src.father.selfimprove.cross_template_analysis import compute_cross_template_metrics

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.1)

    # Create canary entries
    variant_b = await _get_variant(sm, 1, "B")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", bridge_id=1, outcome_status="answered")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", bridge_id=1, outcome_status="answered")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", bridge_id=1, outcome_status="unanswered")

    result = await compute_cross_template_metrics(1, 7, db_cfg)

    assert "canary_metrics" in result
    assert "kozmeticki_salon" in result["canary_metrics"]
    canary = result["canary_metrics"]["kozmeticki_salon"]
    assert canary["canary_percentage"] == 0.1
    assert canary["entries_count"] == 3
    assert canary["answered"] == 2
    assert canary["unanswered"] == 1


@pytest.mark.asyncio
async def test_compute_cross_template_metrics_propagated(sm, db_cfg):
    """Propagated variants tracked per target template."""
    from src.father.selfimprove.cross_template_analysis import compute_cross_template_metrics

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])

    variant_b = await _get_variant(sm, 1, "B")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "propagated")

    result = await compute_cross_template_metrics(1, 7, db_cfg)

    assert "propagated_variants" in result
    assert "kozmeticki_salon" in result["propagated_variants"]
    assert result["propagated_variants"]["kozmeticki_salon"] == [variant_b.id]
    assert result["total_propagated_entries"] == 1


@pytest.mark.asyncio
async def test_compute_cross_template_metrics_multiple_targets(sm, db_cfg):
    """Multiple target templates handled correctly."""
    from src.father.selfimprove.cross_template_analysis import compute_cross_template_metrics

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon", "masaza"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.1)
    await _create_bridge(sm, 2, "frizer", "masaza", status="canary", canary_pct=0.2)

    variant_b = await _get_variant(sm, 1, "B")

    # Add entries for both targets
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", bridge_id=1)
    await _create_cross_template_entries(sm, 1, variant_b.id, "masaza", "canary", bridge_id=2)
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "propagated", bridge_id=1)

    result = await compute_cross_template_metrics(1, 7, db_cfg)

    assert "kozmeticki_salon" in result["canary_metrics"]
    assert "masaza" in result["canary_metrics"]
    assert result["canary_metrics"]["kozmeticki_salon"]["canary_percentage"] == 0.1
    assert result["canary_metrics"]["masaza"]["canary_percentage"] == 0.2
    assert "kozmeticki_salon" in result["propagated_variants"]
    assert result["total_propagated_entries"] == 1


@pytest.mark.asyncio
async def test_compute_cross_template_metrics_only_active_bridges(sm, db_cfg):
    """Only canary/active bridges considered, paused excluded."""
    from src.father.selfimprove.cross_template_analysis import compute_cross_template_metrics

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon", "masaza"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.1)
    await _create_bridge(sm, 2, "frizer", "masaza", status="paused", canary_pct=0.5)

    variant_b = await _get_variant(sm, 1, "B")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", bridge_id=1)

    result = await compute_cross_template_metrics(1, 7, db_cfg)

    # Only bridge 1 (canary) should appear
    assert "kozmeticki_salon" in result["canary_metrics"]
    assert result["canary_metrics"]["kozmeticki_salon"]["canary_percentage"] == 0.1
    # Paused bridge should not appear
    assert "masaza" not in result["canary_metrics"]


@pytest.mark.asyncio
async def test_compute_cross_template_metrics_no_entries(sm, db_cfg):
    """No cross-template entries returns empty metrics."""
    from src.father.selfimprove.cross_template_analysis import compute_cross_template_metrics

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.1)

    result = await compute_cross_template_metrics(1, 7, db_cfg)

    assert result["canary_metrics"] == {}
    assert result["propagated_variants"] == {}
    assert result["total_propagated_entries"] == 0


@pytest.mark.asyncio
async def test_compute_cross_template_metrics_not_cross_template(sm, db_cfg):
    """Non-cross-template experiment returns empty dict."""
    from src.father.selfimprove.cross_template_analysis import compute_cross_template_metrics

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", [], ["A", "B"])

    result = await compute_cross_template_metrics(1, 7, db_cfg)

    assert result == {"canary_metrics": {}, "propagated_variants": {}, "total_propagated_entries": 0}


@pytest.mark.asyncio
async def test_compute_cross_template_metrics_experiment_not_found(sm, db_cfg):
    """Non-existent experiment returns empty dict."""
    from src.father.selfimprove.cross_template_analysis import compute_cross_template_metrics

    result = await compute_cross_template_metrics(999, 7, db_cfg)

    assert result == {}


# ============================================================
# SLICE 2: aggregate_results_cross_template (main entry point)
# Tests focus on structure and cross_template metrics since per-template
# aggregation depends on complex measure_outcome chain.
# ============================================================

@pytest.mark.asyncio
async def test_aggregate_results_cross_template_structure(sm, db_cfg):
    """Full aggregation returns correct structure with cross-template metrics."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])
    await _create_bridge(sm, 1, "frizer", "kozmeticki_salon", status="canary", canary_pct=0.1)

    variant_b = await _get_variant(sm, 1, "B")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "propagated")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "canary", outcome_status="answered")

    result = await aggregate_results_cross_template(1, window_days=7, db_cfg=db_cfg)

    # Check structure
    assert "source_template" in result
    assert "target_templates" in result
    assert "cross_template" in result

    # Source template - may be empty due to missing measurement data
    assert result["source_template"]["experiment_id"] == 1
    assert len(result["source_template"]["variants"]) == 2

    # Target template
    assert "kozmeticki_salon" in result["target_templates"]
    target = result["target_templates"]["kozmeticki_salon"]
    assert target["experiment_id"] == 1
    assert len(target["variants"]) == 2

    # Cross-template metrics (these work with real DB)
    cross = result["cross_template"]
    assert "canary_metrics" in cross
    assert "kozmeticki_salon" in cross["canary_metrics"]
    assert "propagated_variants" in cross
    assert "kozmeticki_salon" in cross["propagated_variants"]
    assert cross["total_propagated_entries"] == 1


@pytest.mark.asyncio
async def test_aggregate_results_cross_template_not_cross_template(sm, db_cfg):
    """Non-cross-template experiment returns empty cross_template."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", [], ["A", "B"])

    result = await aggregate_results_cross_template(1, window_days=7, db_cfg=db_cfg)

    assert result["source_template"] is not None
    assert result["target_templates"] == {}
    assert result["cross_template"] == {"canary_metrics": {}, "propagated_variants": {}, "total_propagated_entries": 0}


@pytest.mark.asyncio
async def test_aggregate_results_cross_template_experiment_not_found(sm, db_cfg):
    """Non-existent experiment returns empty dict."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template

    result = await aggregate_results_cross_template(999, window_days=7, db_cfg=db_cfg)

    assert result == {}


# ============================================================
# SLICE 3: aggregate_results_by_template (per-template)
# Tests verify structure; actual metrics need full measurement chain
# ============================================================

@pytest.mark.asyncio
async def test_aggregate_results_by_template_source_structure(sm, db_cfg):
    """Source template returns correct structure."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_by_template

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])

    result = await aggregate_results_by_template(1, "frizer", window_days=7, db_cfg=db_cfg)

    assert result["experiment_id"] == 1
    assert result["window_days"] == 7
    assert len(result["variants"]) == 2

    # Both variants present
    names = {v["variant_name"] for v in result["variants"]}
    assert names == {"A", "B"}


@pytest.mark.asyncio
async def test_aggregate_results_by_template_target_with_entries(sm, db_cfg):
    """Target template with cross-template entries returns structure."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_by_template

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])

    variant_b = await _get_variant(sm, 1, "B")
    await _create_cross_template_entries(sm, 1, variant_b.id, "kozmeticki_salon", "propagated")

    result = await aggregate_results_by_template(1, "kozmeticki_salon", window_days=7, db_cfg=db_cfg)

    assert result["experiment_id"] == 1
    assert result["window_days"] == 7
    assert len(result["variants"]) == 2


@pytest.mark.asyncio
async def test_aggregate_results_by_template_target_no_entries(sm, db_cfg):
    """Target template with no cross-template entries returns zero metrics."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_by_template

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])

    result = await aggregate_results_by_template(1, "kozmeticki_salon", window_days=7, db_cfg=db_cfg)

    assert result["experiment_id"] == 1
    assert len(result["variants"]) == 2

    for v in result["variants"]:
        assert v["sample_size"] == 0
        assert v["question_reduction_rate"] is None
        assert v["p_value"] is None
        assert v["outcome_status"] == "insufficient_data"


@pytest.mark.asyncio
async def test_aggregate_results_by_template_window_days(sm, db_cfg):
    """Window days parameter passed correctly."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_by_template

    await _create_bot_registry(sm, "bot1", "frizer")
    await _create_experiment_with_variants(sm, 1, "frizer", ["kozmeticki_salon"], ["A", "B"])

    result = await aggregate_results_by_template(1, "frizer", window_days=14, db_cfg=db_cfg)

    assert result["window_days"] == 14
    assert result["experiment_id"] == 1
