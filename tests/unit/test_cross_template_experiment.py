"""Tests for cross-template experiment lifecycle hooks (SI-5 v2-4)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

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
        "f_cross_bot_kb_entries",
        "f_cross_bot_experiment_entry",
        "f_cross_template_bridge",
        "f_cross_template_bridge_log",
    }
    for key, table in list(Base.metadata.tables.items()):
        if key.startswith("father.") and key.replace("father.", "", 1) in exp_tables:
            new_key = key.replace("father.", "", 1)
            Base.metadata._add_table(new_key, table.schema, table)


@pytest.fixture
async def sm(tmp_db_path):
    """Test sessionmaker with metadata fix and JSONB support."""
    engine = create_async_engine(tmp_db_path, echo=False)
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
    monkeypatch.setattr("src.father.selfimprove.cross_template_experiment.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.cross_template.get_sessionmaker", lambda _cfg: sm)


@pytest.mark.asyncio
async def test_propagate_winning_variant_skips_non_cross_template(sm, db_cfg):
    """When cross_template_enabled=False, propagate_winning_variant should early-return."""
    from src.father.selfimprove.cross_template_experiment import propagate_winning_variant
    from src.models.father import Experiment

    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="src", variant_type="price",
            status="running", cross_template_enabled=False
        )
        session.add(exp)
        await session.commit()

    result = await propagate_winning_variant(db_cfg, 1, 1)
    assert result is None


@pytest.mark.asyncio
async def test_retract_returns_counts(sm, db_cfg):
    """retract_propagated_variant should return a dict with retracted info."""
    from src.father.selfimprove.cross_template_experiment import retract_propagated_variant
    from src.models.father import CrossBotKBEntry, CrossTemplateBridge, Experiment

    async with sm() as session:
        bridge = CrossTemplateBridge(
            id=1, source_template="src", target_template="tgt",
            industry_category="test", similarity_score=0.9, status="active"
        )
        session.add(bridge)

        exp = Experiment(
            id=1, name="test", template="src", variant_type="price",
            status="running", cross_template_enabled=True
        )
        session.add(exp)

        kb_entry = CrossBotKBEntry(
            template="tgt", question_hash="h1", question_text="q", answer_text="a",
            intent="cross_template_bridge", source_bot_id="src",
            cross_template_source=True, propagation_active=True, experiment_id=1
        )
        session.add(kb_entry)
        await session.commit()
        kb_id = kb_entry.id

    result = await retract_propagated_variant(db_cfg, 1, 1, "test")
    assert "retracted" in str(result).lower()
    assert result["retracted_count"] == 1
    assert result["bridge_id"] == 1
    assert result["target_template"] == "tgt"

    # Verify KB entry was deactivated
    async with sm() as session:
        entry = await session.get(CrossBotKBEntry, kb_id)
        assert entry.propagation_active is False
        assert "retracted_at" in entry.confidence_breakdown


@pytest.mark.asyncio
async def test_start_experiment_with_bridges_activates_canary(sm, db_cfg):
    """start_experiment_with_bridges should activate canary for matching paused bridges."""
    from src.father.selfimprove.cross_template_experiment import start_experiment_with_bridges
    from src.models.father import CrossTemplateBridge, Experiment

    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="src", variant_type="price",
            status="running", cross_template_enabled=True,
            target_templates=["tgt"], traffic_allocation={"canary": 0.1}
        )
        session.add(exp)

        bridge = CrossTemplateBridge(
            id=1, source_template="src", target_template="tgt",
            industry_category="test", similarity_score=0.9,
            status="paused", max_concurrent_experiments=3,
            current_experiments=0, canary_percentage=0.0
        )
        session.add(bridge)
        await session.commit()

    with patch("src.father.selfimprove.cross_template_experiment.activate_bridge_canary", new_callable=AsyncMock) as mock_activate:
        await start_experiment_with_bridges(db_cfg, 1)
        mock_activate.assert_called_once()

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.canary_percentage == 0.1
        assert bridge.ab_experiments_running == 1
        assert bridge.current_experiments == 1


@pytest.mark.asyncio
async def test_pause_experiment_with_bridges_drains(sm, db_cfg):
    """pause_experiment_with_bridges should set bridges to draining, wait, then pause."""
    from src.father.selfimprove.cross_template_experiment import pause_experiment_with_bridges
    from src.models.father import CrossTemplateBridge, Experiment

    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="src", variant_type="price",
            status="running", cross_template_enabled=True,
            target_templates=["tgt"]
        )
        session.add(exp)

        bridge = CrossTemplateBridge(
            id=1, source_template="src", target_template="tgt",
            industry_category="test", similarity_score=0.9,
            status="canary"
        )
        session.add(bridge)
        await session.commit()

    with patch("src.father.selfimprove.cross_template_experiment._drain_bridge_in_flight", new_callable=AsyncMock) as mock_drain:
        await pause_experiment_with_bridges(db_cfg, 1)
        mock_drain.assert_called_once_with(1, db_cfg)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "paused"


@pytest.mark.asyncio
async def test_resume_experiment_with_bridges_resumes_canary(sm, db_cfg):
    """resume_experiment_with_bridges should set paused bridges to canary."""
    from src.father.selfimprove.cross_template_experiment import resume_experiment_with_bridges
    from src.models.father import CrossTemplateBridge, Experiment

    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="src", variant_type="price",
            status="running", cross_template_enabled=True,
            target_templates=["tgt"]
        )
        session.add(exp)

        bridge = CrossTemplateBridge(
            id=1, source_template="src", target_template="tgt",
            industry_category="test", similarity_score=0.9,
            status="paused"
        )
        session.add(bridge)
        await session.commit()

    await resume_experiment_with_bridges(db_cfg, 1)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.status == "canary"


@pytest.mark.asyncio
async def test_conclude_experiment_with_bridges_calls_propagate(sm, db_cfg):
    """conclude_experiment_with_bridges should call propagate_winning_variant."""
    from src.father.selfimprove.cross_template_experiment import conclude_experiment_with_bridges

    with patch("src.father.selfimprove.cross_template_experiment.propagate_winning_variant", new_callable=AsyncMock) as mock_propagate:
        await conclude_experiment_with_bridges(db_cfg, 1, 42)
        mock_propagate.assert_called_once_with(db_cfg, 1, 42)


@pytest.mark.asyncio
async def test_propagate_winning_variant_creates_kb_entries(sm, db_cfg):
    """propagate_winning_variant should create KB entries and experiment entries for active bridges."""
    from src.father.selfimprove.cross_template_experiment import propagate_winning_variant
    from src.models.father import (
        CrossBotExperimentEntry,
        CrossBotKBEntry,
        CrossTemplateBridge,
        Experiment,
        ExperimentVariant,
    )

    async with sm() as session:
        exp = Experiment(
            id=1, name="test", template="src", variant_type="price",
            status="running", cross_template_enabled=True,
            target_templates=["tgt"]
        )
        session.add(exp)

        variant = ExperimentVariant(
            experiment_id=1, name="winner", config={"answer": "winning answer"},
            weight=1.0, is_control=False
        )
        session.add(variant)
        await session.flush()
        variant_id = variant.id

        bridge = CrossTemplateBridge(
            id=1, source_template="src", target_template="tgt",
            industry_category="test", similarity_score=0.9,
            status="active", source_template_version="v1",
            target_template_version="v2",
            ab_experiments_running=1, current_experiments=1
        )
        session.add(bridge)
        await session.commit()

    await propagate_winning_variant(db_cfg, 1, variant_id)

    async with sm() as session:
        bridge = await session.get(CrossTemplateBridge, 1)
        assert bridge.last_propagated_at is not None
        assert bridge.ab_experiments_running == 0
        assert bridge.current_experiments == 0
        assert bridge.status == "active"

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

        # Check experiment entry was created
        exp_entries = (await session.execute(
            select(CrossBotExperimentEntry).where(CrossBotExperimentEntry.experiment_id == 1)
        )).scalars().all()
        assert len(exp_entries) == 1
        exp_entry = exp_entries[0]
        assert exp_entry.assignment_type == "propagated"
        assert exp_entry.bridge_id == 1
        assert exp_entry.template == "tgt"
        assert exp_entry.variant_id == variant_id


@pytest.mark.asyncio
async def test_drain_bridge_in_flight_waits_and_exits(sm, db_cfg):
    """_drain_bridge_in_flight should exit immediately when no in-flight entries."""
    from src.father.selfimprove.cross_template_experiment import _drain_bridge_in_flight

    # No in-flight entries for bridge 1 - should return immediately
    await _drain_bridge_in_flight(1, db_cfg, timeout_seconds=30)
    # If we get here without timeout, test passes


@pytest.mark.asyncio
async def test_drain_bridge_in_flight_timeout_logs_warning(sm, db_cfg):
    """_drain_bridge_in_flight should log warning on timeout but not block."""
    from src.father.selfimprove.cross_template_experiment import _drain_bridge_in_flight
    from src.models.father import CrossBotExperimentEntry

    async with sm() as session:
        # Add in-flight entry that never completes
        session.add(CrossBotExperimentEntry(
            experiment_id=1, crossbot_kb_entry_id=1, variant_id=1,
            bridge_id=1, template="tgt", assignment_type="propagated",
            bucket="v1:winner", propagated_at=datetime.now(timezone.utc),
            outcome_status=None
        ))
        await session.commit()

    # Use a very short timeout and patch sleep to speed up test
    with patch("asyncio.sleep", new_callable=AsyncMock):
        with patch("src.father.selfimprove.cross_template_experiment.logger.warning") as mock_warning:
            await _drain_bridge_in_flight(1, db_cfg, timeout_seconds=0.01)
            # Give it a moment to run
            await asyncio.sleep(0.05)
            mock_warning.assert_called_once()
            assert "timeout" in mock_warning.call_args[0][0].lower()
