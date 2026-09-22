"""End-to-end integration tests for the Experiment Dashboard."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

os.environ.setdefault("CROSS_TEMPLATE_EXPERIMENTS", "true")

from src.config import DatabaseConfig
from src.models import Base
from src.models.father import (
    CrossBotExperimentEntry,
    CrossBotKBEntry,
    CrossTemplateBridge,
    Experiment,
    ExperimentVariant,
)

# Register JSONB -> JSON compilation for SQLite

@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


class TestDatabaseConfig(DatabaseConfig):
    host: str = ""
    port: int = 1
    user: str = ""
    password: str = ""
    database: str = ""
    db_schema: str = "father"

    @property
    def url(self) -> str:
        return "sqlite+aiosqlite:///:memory:"


_test_db_cfg = TestDatabaseConfig()


@pytest.fixture(scope="function")
async def db_ctx():
    """Create in-memory SQLite database for testing with shared sessionmaker."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    # Strip schemas from tables for SQLite testing
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    # Patch get_sessionmaker in cross_template_analysis to use our sessionmaker
    import src.father.selfimprove.cross_template_analysis as cta
    original_get_sessionmaker_cta = cta.get_sessionmaker
    cta.get_sessionmaker = lambda _cfg: sm

    # Also patch analysis module
    import src.father.selfimprove.analysis as ana
    original_get_sessionmaker_ana = ana.get_sessionmaker
    ana.get_sessionmaker = lambda _cfg: sm

    # Patch get_sessionmaker in cross_template_experiment and cross_template modules
    import src.father.selfimprove.cross_template_experiment as cte
    original_get_sessionmaker_cte = cte.get_sessionmaker
    cte.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.cross_template as ct
    original_get_sessionmaker_ct = ct.get_sessionmaker
    ct.get_sessionmaker = lambda _cfg: sm

    # Also patch the database module get_sessionmaker
    import src.database as db_mod
    original_get_sessionmaker_db = db_mod.get_sessionmaker
    db_mod.get_sessionmaker = lambda _cfg: sm

    # Create a session factory that yields sessions from the shared sessionmaker
    class _SessionContext:
        def __init__(self, sessionmaker):
            self.sessionmaker = sessionmaker
            self.session = None

        async def __aenter__(self):
            self.session = self.sessionmaker()
            return self.session

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            await self.session.close()

    try:
        yield lambda: _SessionContext(sm)
    finally:
        import src.database as db_mod
        import src.father.selfimprove.analysis as ana
        import src.father.selfimprove.cross_template as ct
        import src.father.selfimprove.cross_template_analysis as cta
        import src.father.selfimprove.cross_template_experiment as cte
        cta.get_sessionmaker = original_get_sessionmaker_cta
        ana.get_sessionmaker = original_get_sessionmaker_ana
        cte.get_sessionmaker = original_get_sessionmaker_cte
        ct.get_sessionmaker = original_get_sessionmaker_ct
        db_mod.get_sessionmaker = original_get_sessionmaker_db
        await engine.dispose()
        for t, s in original_schemas.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


async def _make_experiment(session, template="tpl_a", targets=None, cross_template_enabled=True):
    """Helper to create an experiment with variants."""
    exp = Experiment(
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
    await session.flush()
    v1 = ExperimentVariant(experiment_id=exp.id, name="A", is_control=True, config={"answer": "A"})
    v2 = ExperimentVariant(experiment_id=exp.id, name="B", is_control=False, config={"answer": "B"})
    session.add_all([v1, v2])
    return exp, v1, v2


def _make_bridge(session, source="tpl_a", target="tpl_b", status="paused"):
    """Helper to create a cross-template bridge."""
    b = CrossTemplateBridge(
        source_template=source,
        target_template=target,
        industry_category="test",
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
    """Test complete lifecycle: start -> propagate -> conclude."""
    from src.father.selfimprove.cross_template import promote_canary
    from src.father.selfimprove.cross_template_experiment import (
        propagate_winning_variant,
        start_experiment_with_bridges,
    )

    async with db_ctx() as session:
        exp, v1, v2 = await _make_experiment(session)
        bridge = CrossTemplateBridge(
            source_template="tpl_a",
            target_template="tpl_b",
            industry_category="test",
            similarity_score=0.9,
            status="paused",
            canary_percentage=0.1,
            source_template_version="1.0",
            target_template_version="1.0",
            current_experiments=0,
            max_concurrent_experiments=3,
        )
        session.add(bridge)
        await session.flush()
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id
        winner_id = v2.id

    # Start experiment - should activate bridge canary
    await start_experiment_with_bridges(_test_db_cfg, exp_id)

    async with db_ctx() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert bridge.status == "canary"
        assert bridge.ab_experiments_running == 1
        assert bridge.current_experiments == 1

    # Promote canary to active before propagating
    await promote_canary(_test_db_cfg, bridge_id)

    # Propagate winner
    await propagate_winning_variant(_test_db_cfg, exp_id, winner_id)

    async with db_ctx() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert bridge.last_propagated_at is not None

        # Check KB entry was created
        kbs = (await session.execute(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
            )
        )).scalars().all()
        assert len(kbs) == 1
        assert kbs[0].propagation_active is True

        # Check experiment entry was created
        entries = (await session.execute(
            select(CrossBotExperimentEntry).where(CrossBotExperimentEntry.experiment_id == exp_id)
        )).scalars().all()
        assert any(e.assignment_type == "propagated" for e in entries)


@pytest.mark.asyncio
async def test_pause_drains_bridge(db_ctx):
    """Test that pausing experiment drains bridge and pauses it."""
    from src.father.selfimprove.cross_template import promote_canary
    from src.father.selfimprove.cross_template_experiment import (
        pause_experiment_with_bridges,
        start_experiment_with_bridges,
    )

    async with db_ctx() as session:
        exp, v1, v2 = await _make_experiment(session)
        bridge = CrossTemplateBridge(
            source_template="tpl_a", target_template="tpl_b", industry_category="test",
            similarity_score=0.9, status="canary", canary_percentage=0.1,
            source_template_version="1.0", target_template_version="1.0",
            current_experiments=0, max_concurrent_experiments=3,
        )
        session.add(bridge)
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id

    # Start experiment
    await start_experiment_with_bridges(_test_db_cfg, exp_id)

    # Promote canary to active
    await promote_canary(_test_db_cfg, bridge_id)

    # Simulate in-flight canary entry
    async with db_ctx() as session:
        session.add(CrossBotExperimentEntry(
            experiment_id=exp_id, crossbot_kb_entry_id=1,
            variant_id=1, bridge_id=bridge_id, template="tpl_b",
            assignment_type="canary", outcome_status=None,
        ))
        await session.commit()

    # Pause experiment - should drain and pause bridge
    await pause_experiment_with_bridges(_test_db_cfg, exp_id)

    async with db_ctx() as session:
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert bridge.status == "paused"


@pytest.mark.asyncio
async def test_retract_propagated_variant(db_ctx):
    """Test retracting a propagated variant deactivates KB entry."""
    from src.father.selfimprove.cross_template_experiment import (
        propagate_winning_variant,
        retract_propagated_variant,
    )

    async with db_ctx() as session:
        exp, v1, v2 = await _make_experiment(session)
        bridge = CrossTemplateBridge(
            source_template="tpl_a", target_template="tpl_b", industry_category="test",
            similarity_score=0.9, status="active", canary_percentage=0.1,
            source_template_version="1.0", target_template_version="1.0",
            current_experiments=0, max_concurrent_experiments=3,
        )
        session.add(bridge)
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id
        winner_id = v2.id

    # Propagate winner first
    await propagate_winning_variant(_test_db_cfg, exp_id, winner_id)

    # Then retract
    result = await retract_propagated_variant(_test_db_cfg, exp_id, bridge_id, "test_retract")
    assert result["status"] == "retracted"
    assert result["retracted_count"] >= 1

    async with db_ctx() as session:
        kbs = (await session.execute(
            select(CrossBotKBEntry).where(
                CrossBotKBEntry.experiment_id == exp_id,
                CrossBotKBEntry.cross_template_source.is_(True),
            )
        )).scalars().all()
        assert all(kb.propagation_active is False for kb in kbs)


@pytest.mark.asyncio
async def test_version_conflict_pauses_experiment_and_bridge(db_ctx):
    """Test that template version conflict auto-pauses experiment and bridge."""
    from src.father.selfimprove.cross_template_scheduler import cron_cross_template_version_check

    async with db_ctx() as session:
        exp = Experiment(
            name="ct-exp", template="tpl_a", status="running", variant_type="ab",
            traffic_allocation={"control": "A", "variants": ["B"], "canary": 0.1},
            cross_template_enabled=True, source_template="tpl_a",
            target_templates=["tpl_b"], bridge_strategy="auto", propagation_mode="canary",
        )
        session.add(exp)
        await session.flush()
        v1 = ExperimentVariant(experiment_id=exp.id, name="A", is_control=True, config={"answer": "A"})
        v2 = ExperimentVariant(experiment_id=exp.id, name="B", is_control=False, config={"answer": "B"})
        session.add_all([v1, v2])

        bridge = CrossTemplateBridge(
            source_template="tpl_a", target_template="tpl_b", industry_category="test",
            similarity_score=0.9, status="active", canary_percentage=0.1,
            source_template_version="1.0", target_template_version="1.0",
            current_experiments=0, max_concurrent_experiments=3,
        )
        session.add(bridge)
        # Create a mismatch: bump KB version so bridge version is stale
        session.add(CrossBotKBEntry(
            template="tpl_a", question_hash="h1", question_text="q",
            answer_text="a", intent="x", language="sr", source_bot_id="b1",
            template_version="2.0",  # newer than bridge "1.0"
            source_template_version="2.0",  # for version conflict check
            propagation_active=True,
        ))
        await session.commit()
        exp_id = exp.id
        bridge_id = bridge.id

    app = {"db_cfg": _test_db_cfg}
    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("CROSS_TEMPLATE_EXPERIMENTS", "true")
        from src.father.selfimprove.cross_template_scheduler import (
            cron_cross_template_version_check,
        )
        await cron_cross_template_version_check(app)

    async with db_ctx() as session:
        exp = await session.get(Experiment, exp_id)
        bridge = await session.get(CrossTemplateBridge, bridge_id)
        assert exp.status == "paused"
        assert exp.pause_reason is not None
        assert "template_version_conflict" in exp.pause_reason
        assert bridge.status == "paused"
        assert bridge.guardrail_pause_reason is not None


@pytest.mark.asyncio
async def test_cross_template_aggregation(db_ctx):
    """Test cross-template results aggregation."""
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template

    async with db_ctx() as session:
        exp = Experiment(
            name="ct-exp", template="tpl_a", status="running", variant_type="ab",
            traffic_allocation={"control": "A", "variants": ["B"], "canary": 0.1},
            cross_template_enabled=True, source_template="tpl_a",
            target_templates=["tpl_b"], bridge_strategy="auto", propagation_mode="canary",
        )
        session.add(exp)
        await session.flush()
        v1 = ExperimentVariant(experiment_id=exp.id, name="A", is_control=True, config={"answer": "A"})
        v2 = ExperimentVariant(experiment_id=exp.id, name="B", is_control=False, config={"answer": "B"})
        session.add_all([v1, v2])

        bridge = CrossTemplateBridge(
            source_template="tpl_a", target_template="tpl_b", industry_category="test",
            similarity_score=0.9, status="paused", canary_percentage=0.1,
            source_template_version="1.0", target_template_version="1.0",
            current_experiments=0, max_concurrent_experiments=3,
        )
        session.add(bridge)
        await session.commit()
        exp_id = exp.id

    result = await aggregate_results_cross_template(exp_id, window_days=7, db_cfg=_test_db_cfg)

    assert "source_template" in result
    assert "target_templates" in result
    assert "cross_template" in result
    assert result["source_template"]["experiment_id"] == exp_id


@pytest.mark.asyncio
async def test_sse_event_emission(db_ctx):
    """Test that SSE event emission works correctly."""
    from unittest.mock import MagicMock, patch

    from src.godfather.services import get_experiment_events

    with patch("src.godfather.services_events.get_bandit_visualization") as mock_bandit:
        mock_variant = MagicMock()
        mock_variant.variant_id = 1
        mock_variant.allocations = [
            {"probability": 0.5, "alpha": 10.0, "beta": 8.0},
        ]
        mock_variant.experiment_id = 1
        mock_variant.variant_id = 1

        mock_bandit.return_value = {
            "variants": [
                {"variant_id": 1, "experiment_id": 1, "allocations": [
                    {"probability": 0.5, "alpha": 10.0, "beta": 8.0},
                ]}
            ]
        }

        last_state = {"bandit": {}, "sequential": {}, "guardrails": {}}
        events = await get_experiment_events("bot1", last_state, None)

        assert len(events) >= 1
        assert events[0]["type"] == "bandit_update"
        assert events[0]["variant_id"] == 1
        assert events[0]["probability"] == 0.5
        assert events[0]["alpha"] == 10.0
        assert events[0]["beta"] == 8.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
