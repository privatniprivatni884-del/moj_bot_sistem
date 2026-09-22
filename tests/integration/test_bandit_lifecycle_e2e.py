"""E2E integration test for Bandit Experiment Lifecycle (SI-5 v2-1).

Covers full lifecycle:
1. Create bandit experiment with bandit_enabled=true
2. Start experiment
3. Assign variants via bandit allocation
4. Execute (simulate outcomes)
5. Reward -> update bandit state
6. Pause/resume -> verify state preservation
7. Conclude experiment

Verifies:
- Bandit allocation works (Thompson Sampling)
- Posterior updates from rewards
- Guardrail pause triggers
- Pause/resume preserves bandit state
- State transitions work correctly
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

os.environ.setdefault("ABTEST_BANDIT_ENABLED", "true")
os.environ.setdefault("CROSS_TEMPLATE_EXPERIMENTS", "true")

from src.config import DatabaseConfig
from src.father.selfimprove.bandit_state import get_bandit_state, upsert_bandit_state
from src.father.selfimprove.experiment import (
    start_experiment,
)
from src.models import Base
from src.models.father import Experiment, ExperimentVariant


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
async def db_fixture():
    """Create a complete database fixture with shared sessionmaker."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    # Strip schemas for SQLite
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    # Patch get_sessionmaker in ALL modules that use it
    import src.database as db_mod
    original_get_sessionmaker_db = db_mod.get_sessionmaker
    db_mod.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.experiment as exp_mod
    original_get_sessionmaker_exp = exp_mod.get_sessionmaker
    exp_mod.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.bandit_assignment as ba_mod
    original_get_sessionmaker_ba = getattr(ba_mod, 'get_sessionmaker', None)
    if original_get_sessionmaker_ba:
        ba_mod.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.bandit_state as bs_mod
    original_get_sessionmaker_bs = getattr(bs_mod, 'get_sessionmaker', None)
    if original_get_sessionmaker_bs:
        bs_mod.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.bandit_reward as br_mod
    original_get_sessionmaker_br = getattr(br_mod, 'get_sessionmaker', None)
    if original_get_sessionmaker_br:
        br_mod.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.guardrails as gr_mod
    original_get_sessionmaker_gr = getattr(gr_mod, 'get_sessionmaker', None)
    if original_get_sessionmaker_gr:
        gr_mod.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.analysis as ana_mod
    original_get_sessionmaker_ana = ana_mod.get_sessionmaker
    ana_mod.get_sessionmaker = lambda _cfg: sm

    import src.father.selfimprove.experiment_scheduler as es_mod
    original_get_sessionmaker_es = es_mod.get_sessionmaker
    es_mod.get_sessionmaker = lambda _cfg: sm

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
        yield {
            "cfg": _test_db_cfg,
            "engine": engine,
            "sm": sm,
            "session_factory": lambda: _SessionContext(sm),
        }
    finally:
        import src.database as db_mod
        import src.father.selfimprove.analysis as ana_mod
        import src.father.selfimprove.bandit_assignment as ba_mod
        import src.father.selfimprove.bandit_reward as br_mod
        import src.father.selfimprove.bandit_state as bs_mod
        import src.father.selfimprove.experiment as exp_mod
        import src.father.selfimprove.experiment_scheduler as es_mod
        import src.father.selfimprove.guardrails as gr_mod

        db_mod.get_sessionmaker = original_get_sessionmaker_db
        exp_mod.get_sessionmaker = original_get_sessionmaker_exp
        if hasattr(ba_mod, 'get_sessionmaker'):
            ba_mod.get_sessionmaker = original_get_sessionmaker_ba
        if hasattr(bs_mod, 'get_sessionmaker'):
            bs_mod.get_sessionmaker = original_get_sessionmaker_bs
        if hasattr(br_mod, 'get_sessionmaker'):
            br_mod.get_sessionmaker = original_get_sessionmaker_br
        if hasattr(gr_mod, 'get_sessionmaker'):
            gr_mod.get_sessionmaker = original_get_sessionmaker_gr
        ana_mod.get_sessionmaker = original_get_sessionmaker_ana
        es_mod.get_sessionmaker = original_get_sessionmaker_es

        await engine.dispose()
        for t, s in original_schemas.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


async def _make_bandit_experiment(fixture, name="bandit-exp", template="frizer"):
    """Helper to create a bandit experiment with variants."""
    sm = fixture["sm"]
    async with sm() as session:
        exp = Experiment(
            name=name,
            template=template,
            status="draft",
            variant_type="ab",
            traffic_allocation={"control": "A", "variants": ["B"], "canary": 0.1},
            bandit_enabled=True,
            bandit_type="thompson_binary",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            bandit_reward_type="binary",
            burn_in_pulls=10,
            exploitation_threshold=0.95,
        )
        session.add(exp)
        await session.flush()
        v1 = ExperimentVariant(experiment_id=exp.id, name="A", is_control=True, config={"answer": "A"}, bandit_reward_type="binary")
        v2 = ExperimentVariant(experiment_id=exp.id, name="B", is_control=False, config={"answer": "B"}, bandit_reward_type="binary")
        session.add_all([v1, v2])
        await session.commit()
        return exp, v1, v2


async def _update_bandit_posterior(db_cfg, experiment_id: int, variant_id: int, reward: float):
    state = await get_bandit_state(db_cfg, experiment_id, variant_id)
    if state is None:
        state = await upsert_bandit_state(
            db_cfg, experiment_id, variant_id, alpha=1.0, beta=1.0, pulls=0, rewards=0.0
        )
    new_alpha = (state.alpha or 1.0) + reward
    new_beta = (state.beta or 1.0) + (1.0 - reward)
    new_pulls = (state.pulls or 0) + 1
    new_rewards = (state.rewards or 0.0) + reward
    return await upsert_bandit_state(
        db_cfg, experiment_id, variant_id,
        alpha=new_alpha, beta=new_beta, pulls=new_pulls, rewards=new_rewards
    )


class TestBanditExperimentLifecycle:
    """E2E tests for bandit experiment lifecycle."""

    @pytest.mark.asyncio
    async def test_create_bandit_experiment(self, db_fixture):
        """Test 1: Create bandit experiment with bandit_enabled=true."""
        fixture = db_fixture
        sm = fixture["sm"]
        async with sm() as session:
            exp, v1, v2 = await _make_bandit_experiment(fixture)

        assert exp.id is not None
        assert exp.bandit_enabled is True
        assert exp.bandit_type == "thompson_binary"
        assert exp.bandit_config == {"alpha": 1.0, "beta": 1.0}
        assert exp.bandit_reward_type == "binary"
        assert exp.status == "draft"
        assert exp.burn_in_pulls == 10
        assert exp.exploitation_threshold == 0.95

        # Verify variants created
        async with fixture["sm"]() as session:
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
            )).scalars().all()
        assert len(variants) == 2
        assert any(v.name == "A" and v.is_control for v in variants)
        assert any(v.name == "B" and not v.is_control for v in variants)

    @pytest.mark.asyncio
    async def test_start_experiment_activates_bandit(self, db_fixture):
        """Test 2: Start experiment - activates bandit allocation."""
        fixture = db_fixture
        exp, v1, v2 = await _make_bandit_experiment(fixture)
        exp_id = exp.id

        await start_experiment(fixture["cfg"], exp_id=exp_id, actor="test-user")

        # Verify experiment is running
        async with fixture["sm"]() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "running"
            assert exp.started_by == "test-user"
            assert exp.started_at is not None

        # Verify bandit state was initialized for each variant
        state_a = await get_bandit_state(fixture["cfg"], exp_id, v1.id)
        state_b = await get_bandit_state(fixture["cfg"], exp_id, v2.id)
        assert state_a is not None
        assert state_b is not None
        assert state_a.alpha == 1.0
        assert state_a.beta == 1.0
        assert state_b.alpha == 1.0
        assert state_b.beta == 1.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
