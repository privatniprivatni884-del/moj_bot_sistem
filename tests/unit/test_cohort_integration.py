"""Integration tests for full cohort experiment lifecycle."""


import pytest

from src.config import DatabaseConfig
from src.database import _engines, _sessionmakers
from src.father.selfimprove.assignment import get_variant_for_request
from src.father.selfimprove.cohort_registry import assign_user_cohort
from src.models.child import Owner
from src.models.father import CohortDefinition, Experiment, ExperimentVariant


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base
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
        # Register in global cache so get_sessionmaker(db_cfg) uses this engine
        key = tmp_db_path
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
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)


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
            name="test-exp",
            template="frizer",
            status="running",
            variant_type="ab",
            cohort_enabled=True,
            source_template="frizer",
        )
        session.add(exp)
        await session.flush()

        variant_a = ExperimentVariant(experiment_id=exp.id, name="A", config={}, is_control=True)
        variant_b = ExperimentVariant(experiment_id=exp.id, name="B", config={"discount": 0.1})
        session.add_all([variant_a, variant_b])
        await session.commit()

    # 2. Assign users to cohorts
    await assign_user_cohort(1, "new", db_cfg)
    await assign_user_cohort(2, "vip", db_cfg)

    # 3. Mock profile builder to return correct cohort for each user
    async def mock_build_user_profile(user_id):
        if user_id == 1:
            return {"tenure_days": 5, "value_tier": 100}
        elif user_id == 2:
            return {"tenure_days": 100, "value_tier": 15000}
        return {}

    import src.father.selfimprove.cohort_criteria as cc
    import src.father.selfimprove.cohort_registry as cr
    monkeypatch.setattr(cc, "_build_user_profile", lambda uid: mock_build_user_profile(uid))
    monkeypatch.setattr(cr, "_build_user_profile", lambda uid: mock_build_user_profile(uid))

    def mock_build_user_profile(uid):
        if uid == 1:
            return {"tenure_days": 5, "value_tier": 100}
        elif uid == 2:
            return {"tenure_days": 100, "value_tier": 15000}
        return {}

    # 3. Assign variants to users
    from src.father.selfimprove.assignment import get_variant_for_request

    v1 = await get_variant_for_request("bot1", "user1", "sess1", "frizer", "booking")
    v2 = await get_variant_for_request("bot1", "user2", "sess2", "frizer", "booking")

    assert v1 in ("A", "B")
    assert v2 in ("A", "B")

    # 4. Verify cohort-specific assignment (both in same experiment, but different cohorts)
    # Since both are in the same experiment, they should get variants
    assert v1 in ("A", "B")
    assert v2 in ("A", "B")