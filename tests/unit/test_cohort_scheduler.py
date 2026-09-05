"""Tests for CohortScheduler: re-evaluation + health monitoring cron jobs."""

import os
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from sqlalchemy import select
from src.config import DatabaseConfig
from src.database import get_sessionmaker, _engines, _sessionmakers
from src.models.father import CohortDefinition, CohortHealth, UserCohort, UserCohortHistory, FATHER_SCHEMA
from src.models.child import Owner
from src.father.selfimprove.cohort_scheduler import cron_cohort_reeval, cron_cohort_health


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


async def _seed_cohort_defs(sm):
    async with sm() as session:
        session.add_all([
            CohortDefinition(name="new", display_name="New Users", priority=10, is_default=True, criteria={}, reeval_cron="0 3 * * *", reeval_trigger={"tenure_days": 30}),
            CohortDefinition(name="returning", display_name="Returning", priority=20, criteria={"tenure_days_min": 30}, reeval_cron="0 3 * * *", reeval_trigger={"tenure_days": 30}),
            CohortDefinition(name="vip", display_name="VIP", priority=50, criteria={"value_tier_min": 10000}, reeval_cron="0 3 * * *", reeval_trigger={"value_tier": 10000}),
        ])
        await session.commit()


def _mock_build_user_profile(mock_tenure=100, mock_value=500):
    """Helper to mock _build_user_profile in both modules."""
    return patch.multiple(
        "src.father.selfimprove.cohort_criteria",
        _build_user_profile=AsyncMock(return_value={"tenure_days": mock_tenure, "value_tier": mock_value, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}),
    ), patch.multiple(
        "src.father.selfimprove.cohort_registry",
        _build_user_profile=AsyncMock(return_value={"tenure_days": mock_tenure, "value_tier": mock_value, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}),
    )


@pytest.mark.asyncio
async def test_cron_cohort_health_creates_metrics(sm, db_cfg):
    from src.father.selfimprove.cohort_registry import assign_user_cohort
    from src.father.selfimprove.cohort_scheduler import cron_cohort_health
    from src.models.father import CohortHealth
    
    # Seed cohort definitions
    await _seed_cohort_defs(sm)
    
    # Seed some users in cohorts
    async with sm() as session:
        session.add_all([
            UserCohort(user_id=1, cohort_name="new", is_active=True),
            UserCohort(user_id=2, cohort_name="returning", is_active=True),
            UserCohort(user_id=3, cohort_name="returning", is_active=True),
        ])
        await session.commit()
    
    # Mock app with db_cfg
    app = {"db_cfg": db_cfg}
    
    # Set env var to enable cohort
    os.environ["COHORT_ENABLED"] = "true"
    
    # Mock _build_user_profile in both modules
    with patch("src.father.selfimprove.cohort_criteria._build_user_profile") as mock_criteria, \
         patch("src.father.selfimprove.cohort_registry._build_user_profile") as mock_registry:
        mock_criteria.return_value = {"tenure_days": 45, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        mock_registry.return_value = {"tenure_days": 45, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        
        await cron_cohort_health(app)
    
    # Verify health metrics created
    async with sm() as session:
        health = (await session.execute(
            select(CohortHealth).where(CohortHealth.cohort_name.in_(["new", "returning"]))
        )).scalars().all()
        assert len(health) >= 1
        
        # Check metrics are reasonable
        for h in health:
            assert h.total_users >= 0
            assert h.active_users >= 0
            assert h.measured_at is not None
    
    del os.environ["COHORT_ENABLED"]


@pytest.mark.asyncio
async def test_cron_cohort_reeval_reassigns(sm, db_cfg):
    from src.father.selfimprove.cohort_registry import assign_user_cohort, get_user_cohort, re_evaluate_user_cohort
    from src.father.selfimprove.cohort_scheduler import cron_cohort_reeval
    from src.models.father import CohortDefinition
    
    # Seed cohort definitions
    await _seed_cohort_defs(sm)
    
    # User in "new" cohort with high tenure -> should move to "returning"
    async with sm() as session:
        session.add(UserCohort(user_id=999, cohort_name="new", is_active=True))
        await session.commit()
    
    # Mock app with db_cfg
    app = {"db_cfg": db_cfg}
    
    # Set env var to enable cohort
    os.environ["COHORT_ENABLED"] = "true"
    
    # Mock _build_user_profile in both modules to return high tenure
    with patch("src.father.selfimprove.cohort_criteria._build_user_profile") as mock_criteria, \
         patch("src.father.selfimprove.cohort_registry._build_user_profile") as mock_registry:
        mock_criteria.return_value = {"tenure_days": 100, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        mock_registry.return_value = {"tenure_days": 100, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        
        await cron_cohort_reeval(app)
    
    # User should now be in "returning" (assuming criteria match)
    cohort = await get_user_cohort(999, db_cfg)
    # The re-evaluation should have moved user to "returning" due to tenure_days=100
    assert cohort == "returning"
    
    # Check history was created
    async with sm() as session:
        history = (await session.execute(
            select(UserCohortHistory).where(UserCohortHistory.user_id == 999)
        )).scalars().all()
        assert len(history) >= 1
        # The last change should be to "returning"
        assert history[-1].new_cohort == "returning"
    
    del os.environ["COHORT_ENABLED"]


@pytest.mark.asyncio
async def test_cron_cohort_health_disabled_when_env_false(sm, db_cfg):
    from src.father.selfimprove.cohort_scheduler import cron_cohort_health
    from src.models.father import CohortHealth
    
    # Seed cohort definitions
    await _seed_cohort_defs(sm)
    
    # Seed some users in cohorts
    async with sm() as session:
        session.add(UserCohort(user_id=1, cohort_name="new", is_active=True))
        await session.commit()
    
    app = {"db_cfg": db_cfg}
    
    # Don't set COHORT_ENABLED - should be disabled by default
    if "COHORT_ENABLED" in os.environ:
        del os.environ["COHORT_ENABLED"]
    
    with patch("src.father.selfimprove.cohort_criteria._build_user_profile") as mock_criteria, \
         patch("src.father.selfimprove.cohort_registry._build_user_profile") as mock_registry:
        mock_criteria.return_value = {"tenure_days": 45, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        mock_registry.return_value = {"tenure_days": 45, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        
        await cron_cohort_health(app)
    
    # Verify no health metrics created
    async with sm() as session:
        health = (await session.execute(
            select(CohortHealth)
        )).scalars().all()
        assert len(health) == 0


@pytest.mark.asyncio
async def test_cron_cohort_reeval_disabled_when_env_false(sm, db_cfg):
    from src.father.selfimprove.cohort_scheduler import cron_cohort_reeval
    from src.father.selfimprove.cohort_registry import get_user_cohort
    
    # Seed cohort definitions
    await _seed_cohort_defs(sm)
    
    async with sm() as session:
        session.add(UserCohort(user_id=999, cohort_name="new", is_active=True))
        await session.commit()
    
    app = {"db_cfg": db_cfg}
    
    # Don't set COHORT_ENABLED
    if "COHORT_ENABLED" in os.environ:
        del os.environ["COHORT_ENABLED"]
    
    with patch("src.father.selfimprove.cohort_criteria._build_user_profile") as mock_criteria, \
         patch("src.father.selfimprove.cohort_registry._build_user_profile") as mock_registry:
        mock_criteria.return_value = {"tenure_days": 100, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        mock_registry.return_value = {"tenure_days": 100, "value_tier": 500, "intent": "price", "template": "default", "min_appointments": 0, "geo": "RS"}
        
        await cron_cohort_reeval(app)
    
    # User should still be in "new" (no re-eval happened)
    cohort = await get_user_cohort(999, db_cfg)
    assert cohort == "new"
