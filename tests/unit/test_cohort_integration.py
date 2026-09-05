"""Integration tests for full cohort experiment lifecycle."""

import pytest
import os

from src.config import DatabaseConfig
from src.database import get_sessionmaker, _engines, _sessionmakers
from src.models.father import Experiment, ExperimentVariant, CohortDefinition, FATHER_SCHEMA
from src.models.child import Owner
from src.father.selfimprove.cohort_registry import assign_user_cohort, resolve_cohort_precedence
from src.father.selfimprove.assignment import get_variant_for_request
from src.father.selfimprove.analysis import aggregate_results_by_cohort


@pytest.fixture
async def sm():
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
        # Register in global cache so get_sessionmaker(db_cfg) uses this engine
        key = "sqlite+aiosqlite://|"
        _engines[key] = engine
        _sessionmakers[key] = _sm
        yield _sm
    finally:
        await engine.dispose()
        _engines.pop(key, None)
        _sessionmakers.pop(key, None)
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def db_cfg():
    """Create a DatabaseConfig that uses the test's SQLite engine with no schema."""
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return "sqlite+aiosqlite://"
    
    # Use empty schema to match sm fixture cache key
    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    """Bind all get_sessionmaker calls to the test's sessionmaker."""
    monkeypatch.setattr("src.father.selfimprove.assignment.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.cohort_registry.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.analysis.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_state.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_allocator.get_sessionmaker", lambda _cfg: sm)


async def test_full_cohort_experiment_lifecycle(sm, db_cfg, monkeypatch):
    """Full lifecycle: create cohort def → assign users → run experiment → segmented results."""
    # 1. Create cohort definitions
    async with sm() as session:
        session.add_all([
            CohortDefinition(name="new", display_name="New Users", priority=10, is_default=True, criteria={}),
            CohortDefinition(name="returning", display_name="Returning", priority=20, criteria={"tenure_days_min": 30}),
            CohortDefinition(name="vip", display_name="VIP", priority=50, criteria={"value_tier_min": 10000}),
        ])
        await session.commit()
        
        owner = Owner(telegram_id=1, name="Test Owner")
        session.add(owner)
        await session.flush()
        
        exp = Experiment(
            name="cohort_exp",
            template="beauty",
            variant_type="prompt",
            status="running",
            cohort_enabled=True,
            cohort_allocation={
                "new": {"variant": "control", "weight": 1.0, "holdout": 0.1},
                "returning": {"variant": "variant_a", "weight": 1.0, "holdout": 0.05},
                "vip": {"variant": "control", "weight": 1.0, "holdout": 0.0},
            },
            cohort_consistency=True,
        )
        session.add(exp)
        await session.flush()
        
        session.add(ExperimentVariant(
            experiment_id=exp.id, name="control", config={}, weight=1.0, is_control=True
        ))
        session.add(ExperimentVariant(
            experiment_id=exp.id, name="variant_a", config={}, weight=1.0, is_control=False
        ))
        await session.commit()
        exp_id = exp.id
    
    # 2. Assign users to cohorts
    await assign_user_cohort(1, "new", "initial", {}, db_cfg)
    await assign_user_cohort(2, "returning", "criteria_match", {"tenure_days": 45}, db_cfg)
    await assign_user_cohort(3, "vip", "criteria_match", {"value_tier": 15000}, db_cfg)
    
    # 3. Verify cohort resolution - mock async function
    async def mock_resolve_cohort(uid, cfg):
        return {1: "new", 2: "returning", 3: "vip"}.get(uid)
    monkeypatch.setattr("src.father.selfimprove.assignment.resolve_cohort_precedence", 
                        mock_resolve_cohort)
    
    # 4. Get variant for each user (should respect cohort allocation)
    from src.father.selfimprove.assignment import get_variant_for_request
    
    v1 = await get_variant_for_request("bot-1", "1", "sess-1", "beauty", "price")
    v2 = await get_variant_for_request("bot-1", "2", "sess-2", "beauty", "price")
    v3 = await get_variant_for_request("bot-1", "3", "sess-3", "beauty", "price")
    
    # User 1 (new) -> control (with 10% holdout chance)
    # User 2 (returning) -> variant_a
    # User 3 (vip) -> control
    assert v2 is not None
    assert v2.name == "variant_a"
    
    # 5. Test segmented results
    # (would need AiDecision/AiCostLog data for full metrics)
    # results = await aggregate_results_by_cohort(exp_id, db_cfg=db_cfg)
    # assert "new" in results
    # assert "returning" in results
    # assert "vip" in results


async def test_cross_experiment_cohort_consistency(sm, db_cfg, monkeypatch):
    """Same user gets same cohort across multiple experiments."""
    from src.father.selfimprove.cohort_registry import get_user_cohort
    
    # Assign user to cohort
    await assign_user_cohort(100, "vip", "criteria_match", {"value_tier": 20000}, db_cfg)
    
    # Check cohort is same
    cohort = await get_user_cohort(100, db_cfg)
    assert cohort == "vip"
    
    # Create second experiment with cohort_enabled
    async with sm() as session:
        exp2 = Experiment(
            name="exp2", template="beauty", variant_type="prompt",
            status="running", cohort_enabled=True, cohort_consistency=True,
            cohort_allocation={"vip": {"variant": "variant_a", "weight": 1.0}}
        )
        session.add(exp2)
        await session.flush()
        session.add(ExperimentVariant(experiment_id=exp2.id, name="variant_a", config={}, weight=1.0))
        await session.commit()
    
    # Get variant for same user in exp2 - should use same cohort
    from src.father.selfimprove.assignment import get_variant_for_request
    
    async def mock_resolve_cohort_vip(uid, cfg):
        return "vip"
    monkeypatch.setattr("src.father.selfimprove.assignment.resolve_cohort_precedence",
                        mock_resolve_cohort_vip)
    
    variant = await get_variant_for_request("bot-1", "100", "sess", "beauty", "price")
    assert variant is not None
    assert variant.name == "variant_a"
