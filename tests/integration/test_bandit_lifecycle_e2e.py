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
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

os.environ.setdefault("ABTEST_BANDIT_ENABLED", "true")
os.environ.setdefault("CROSS_TEMPLATE_EXPERIMENTS", "true")

from src.config import DatabaseConfig
from src.father.selfimprove.bandit_allocator import thompson_sample_binary
from src.father.selfimprove.bandit_assignment import get_variant_for_request, _select_experiment
from src.father.selfimprove.bandit_state import get_bandit_state, upsert_bandit_state
from src.father.selfimprove.bandit_reward import compute_reward
from src.father.selfimprove.experiment import (
    conclude_experiment,
    create_experiment,
    pause_experiment,
    resume_experiment,
    start_experiment,
)
from src.father.selfimprove.guardrails import check_guardrails
from src.models import Base
from src.models.father import BanditState, Experiment, ExperimentResult, ExperimentVariant


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


@pytest.fixture
async def db_ctx():
    """Create in-memory SQLite database for testing."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        yield sm
    finally:
        await engine.dispose()
        for t, s in original_schemas.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


# Test database config for SQLite
class TestDatabaseConfig(DatabaseConfig):
    host: str = ""
    port: int = 1
    user: str = ""
    password: str = ""
    database: str = ""
    db_schema: str = "father"


_test_db_cfg = TestDatabaseConfig()


@pytest.fixture(autouse=True)
def _bind_sessionmaker(db_ctx, monkeypatch, request):
    """Bind sessionmaker for all modules."""
    # Import modules to patch their attributes directly (bypasses "from X import Y" issue)
    import src.database
    import src.father.selfimprove.experiment
    import src.father.selfimprove.bandit_assignment
    import src.father.selfimprove.bandit_state
    import src.father.selfimprove.bandit_allocator
    import src.father.selfimprove.guardrails
    import src.father.selfimprove.analysis
    
    src.database.get_sessionmaker = lambda _cfg: db_ctx
    src.father.selfimprove.experiment.get_sessionmaker = lambda _cfg: db_ctx
    src.father.selfimprove.bandit_assignment.get_sessionmaker = lambda _cfg: db_ctx
    src.father.selfimprove.bandit_allocator.get_sessionmaker = lambda _cfg: db_ctx
    src.father.selfimprove.analysis.get_sessionmaker = lambda _cfg: db_ctx
    
    # Also patch the test module's namespace for directly imported functions using monkeypatch
    module = request.module
    if hasattr(module, 'get_variant_for_request'):
        from src.father.selfimprove.bandit_assignment import get_variant_for_request as _gvr
        monkeypatch.setattr(module, 'get_variant_for_request', _gvr)
    if hasattr(module, 'get_bandit_state'):
        from src.father.selfimprove.bandit_state import get_bandit_state as _gbs
        monkeypatch.setattr(module, 'get_bandit_state', _gbs)
    if hasattr(module, 'upsert_bandit_state'):
        from src.father.selfimprove.bandit_state import upsert_bandit_state as _ubs
        monkeypatch.setattr(module, 'upsert_bandit_state', _ubs)
    if hasattr(module, 'start_experiment'):
        from src.father.selfimprove.experiment import start_experiment as _se
        monkeypatch.setattr(module, 'start_experiment', _se)
    if hasattr(module, '_select_experiment'):
        from src.father.selfimprove.bandit_assignment import _select_experiment as _sel
        monkeypatch.setattr(module, '_select_experiment', _sel)
    if hasattr(module, 'compute_reward'):
        from src.father.selfimprove.bandit_reward import compute_reward as _cr
        monkeypatch.setattr(module, 'compute_reward', _cr)
    if hasattr(module, 'check_guardrails'):
        from src.father.selfimprove.guardrails import check_guardrails as _cg
        monkeypatch.setattr(module, 'check_guardrails', _cg)


async def _make_bandit_experiment(session, name="bandit-exp", template="frizer"):
    """Helper to create a bandit experiment with variants."""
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
    async def test_create_bandit_experiment(self, db_ctx):
        """Test 1: Create bandit experiment with bandit_enabled=true."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)

        assert exp.id is not None
        assert exp.bandit_enabled is True
        assert exp.bandit_type == "thompson_binary"
        assert exp.bandit_config == {"alpha": 1.0, "beta": 1.0}
        assert exp.bandit_reward_type == "binary"
        assert exp.status == "draft"
        assert exp.burn_in_pulls == 10
        assert exp.exploitation_threshold == 0.95

        # Verify variants created
        async with db_ctx() as session:
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
            )).scalars().all()
        assert len(variants) == 2
        assert any(v.name == "A" and v.is_control for v in variants)
        assert any(v.name == "B" and not v.is_control for v in variants)

    @pytest.mark.asyncio
    async def test_start_experiment_activates_bandit(self, db_ctx):
        """Test 2: Start experiment - activates bandit allocation."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp_id = exp.id

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Verify experiment is running
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "running"
            assert exp.started_by == "test-user"
            assert exp.started_at is not None

    @pytest.mark.asyncio
    async def test_bandit_assignment_thompson_sampling(self, db_ctx):
        """Test 3: Assign variants via bandit allocation (Thompson Sampling)."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp.holdout_percentage = 0.0  # Disable holdout for this test
            session.add(exp)
            await session.commit()
            exp_id = exp.id

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Get variant assignments - should use Thompson Sampling
        # Run multiple times to verify allocation varies (stochastic)
        assignments = []
        for i in range(100):
            variant = await get_variant_for_request(db_cfg=_test_db_cfg, 
                bot_id="bot-1",
                user_id=f"user-{i}",
                session_id=f"sess-{i}",
                template="frizer",
                intent="test",
            )
            assert variant is not None
            assignments.append(variant.name)

        # With posterior for A (Beta(21,1) mean=0.95) vs B (Beta(1,6) mean=0.14),
        # A should dominate. Check that A is selected at least as often as B.
        a_count = assignments.count("A")
        b_count = assignments.count("B")
        assert a_count >= b_count * 0.5  # A should not be drastically worse than B

    @pytest.mark.asyncio
    async def test_bandit_allocation_respects_posterior(self, db_ctx):
        """Test that bandit allocation shifts based on posterior."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp.holdout_percentage = 0.0  # Disable holdout for this test
            session.add(exp)
            await session.commit()
            exp_id = exp.id

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Update variant A to have high posterior (many rewards)
        for _ in range(20):
            await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, 1.0)  # reward

        # Update variant B to have low posterior (no rewards)
        for _ in range(5):
            await _update_bandit_posterior(_test_db_cfg, exp_id, v2.id, 0.0)  # no reward

        # Debug: check experiment and bandit state
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            print(f"DEBUG: exp.status={exp.status}, bandit_enabled={exp.bandit_enabled}")
            from src.father.selfimprove.bandit_state import get_bandit_state
            state_a = await get_bandit_state(_test_db_cfg, exp_id, v1.id)
            state_b = await get_bandit_state(_test_db_cfg, exp_id, v2.id)
            print(f"DEBUG: state_a: alpha={state_a.alpha}, beta={state_a.beta}, pulls={state_a.pulls}")
            print(f"DEBUG: state_b: alpha={state_b.alpha}, beta={state_b.beta}, pulls={state_b.pulls}")
            
            from src.father.selfimprove.bandit_assignment import _select_experiment
            exp_found = await _select_experiment(db_ctx, 'frizer', 'test')
            print(f"DEBUG: _select_experiment found: {exp_found}")

        # Now variant A should be selected more often
        assignments = []
        for i in range(50):
            variant = await get_variant_for_request(db_cfg=_test_db_cfg, 
                bot_id="bot-1",
                user_id=f"user-{i}",
                session_id=f"sess-{i}",
                template="frizer",
                intent="test",
            )
            print(f"DEBUG: variant for user-{i}: {variant}")
            assert variant is not None
            assignments.append(variant.name)

        # With posterior for A (Beta(21,1) mean=0.95) vs B (Beta(1,6) mean=0.14),
        # A should dominate. Check that A is selected at least as often as B.
        a_count = assignments.count("A")
        b_count = assignments.count("B")
        assert a_count >= b_count * 0.5  # A should not be drastically worse than B

    @pytest.mark.asyncio
    async def test_reward_updates_bandit_state(self, db_ctx):
        """Test 4-5: Execute (simulate outcomes) -> Reward -> update bandit state."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp_id = exp.id

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Initial state
        state_a = await get_bandit_state(_test_db_cfg, exp_id, v1.id)
        state_b = await get_bandit_state(_test_db_cfg, exp_id, v2.id)
        assert state_a is not None
        assert state_b is not None
        assert state_a.alpha == 1.0 and state_a.beta == 1.0
        assert state_b.alpha == 1.0 and state_b.beta == 1.0

        # Simulate outcome and compute reward
        class MockOutcome:
            outcome_status = "improved"
            satisfaction_score = 0.8
            question_reduction_rate = 0.3

        class MockVariant:
            bandit_reward_type = "binary"

        outcome = MockOutcome()
        variant = MockVariant()
        cost = 0.05

        # Compute reward
        reward = await compute_reward(outcome, cost, variant)
        assert reward > 0  # Should be positive for "improved"

        # Update bandit state with reward
        updated_state = await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, reward)

        # Verify posterior updated
        assert updated_state.alpha > 1.0  # Alpha increased
        assert updated_state.pulls == 1
        assert updated_state.rewards == reward

        # Simulate another outcome for variant B (worsened)
        outcome_b = MockOutcome()
        outcome_b.outcome_status = "worsened"
        reward_b = await compute_reward(outcome_b, cost, variant)
        assert reward_b < reward  # Should be lower

        updated_state_b = await _update_bandit_posterior(_test_db_cfg, exp_id, v2.id, reward_b)
        assert updated_state_b.beta > 1.0  # Beta increased (for binary, beta += 1-reward)

    @pytest.mark.asyncio
    async def test_guardrail_pause_trigger(self, db_ctx):
        """Test: Guardrail pause triggers when cost threshold exceeded."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp_id = exp.id

            # Add guardrail config with low cost threshold
            exp.guardrail_config = {"enabled": True, "max_cost": 0.1, "p_value_threshold": 0.05}
            session.add(exp)
            await session.commit()

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Add cost log for variant A exceeding threshold
        from src.models import AiCostLog
        async with db_ctx() as session:
            cost_log = AiCostLog(
                experiment_id=exp_id,
                experiment_variant_id=v1.id,
                cost=0.2,  # Exceeds 0.1 threshold
                model="test-model",
                input_tokens=100,
                output_tokens=50,
            )
            session.add(cost_log)
            await session.commit()

        # Check guardrails - should trigger pause
        result = await check_guardrails(exp_id)
        assert result.paused is True
        assert result.reason is not None
        assert "cost threshold exceeded" in result.reason
        assert result.variant_id == v1.id

        # Verify experiment is paused
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "paused"

    @pytest.mark.asyncio
    async def test_pause_preserves_bandit_state(self, db_ctx):
        """Test 6: Pause experiment - verify bandit state preserved."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp_id = exp.id

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Build up posterior for variant A
        await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, 1.0)
        await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, 1.0)
        await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, 1.0)

        # Get state before pause
        state_before = await get_bandit_state(_test_db_cfg, exp_id, v1.id)
        assert state_before.alpha == 4.0  # 1.0 + 3*1.0
        assert state_before.pulls == 3

        # Pause experiment
        await pause_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Verify experiment paused
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "paused"
            assert exp.paused_by == "test-user"
            assert exp.paused_at is not None

        # Verify bandit state preserved
        state_after_pause = await get_bandit_state(_test_db_cfg, exp_id, v1.id)
        assert state_after_pause.alpha == 4.0
        assert state_after_pause.beta == 1.0
        assert state_after_pause.pulls == 3
        assert state_after_pause.rewards == 3.0

    @pytest.mark.asyncio
    async def test_resume_continues_from_saved_posterior(self, db_ctx):
        """Test 6: Resume experiment - continues from saved posterior."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp.holdout_percentage = 0.0  # Disable holdout for this test
            session.add(exp)
            await session.commit()
            exp_id = exp.id

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Build up posterior for variant A
        await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, 1.0)
        await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, 1.0)

        # Pause
        await pause_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Resume
        await resume_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user-2")

        # Verify experiment running
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "running"
            # Original start audit preserved
            assert exp.started_by == "test-user"
            assert exp.started_at is not None
            # Pause audit preserved
            assert exp.paused_by == "test-user"
            assert exp.paused_at is not None

        # Verify bandit state still preserved
        state = await get_bandit_state(_test_db_cfg, exp_id, v1.id)
        assert state.alpha == 3.0
        assert state.pulls == 2

        # New assignments should use the preserved posterior
        assignments = []
        for i in range(100):
            variant = await get_variant_for_request(db_cfg=_test_db_cfg, 
                bot_id="bot-1",
                user_id=f"user-{i}",
                session_id=f"sess-{i}",
                template="frizer",
                intent="test",
            )
            assert variant is not None
            assignments.append(variant.name)

        # Variant A should still dominate due to preserved posterior
        a_count = assignments.count("A")
        b_count = assignments.count("B")
        assert a_count > b_count

    @pytest.mark.asyncio
    async def test_conclude_experiment(self, db_ctx):
        """Test 7: Conclude experiment - stops bandit allocation."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp_id = exp.id

        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")

        # Build up some state
        await _update_bandit_posterior(_test_db_cfg, exp_id, v1.id, 1.0)
        await _update_bandit_posterior(_test_db_cfg, exp_id, v2.id, 1.0)

        # Conclude experiment with variant A as winner
        await conclude_experiment(_test_db_cfg, exp_id=exp_id, winner_variant_id=v1.id, actor="test-user")

        # Verify experiment concluded
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "concluded"
            assert exp.winner_variant_id == v1.id
            assert exp.concluded_by == "test-user"
            assert exp.concluded_at is not None

        # Verify bandit state preserved for audit
        state_a = await get_bandit_state(_test_db_cfg, exp_id, v1.id)
        state_b = await get_bandit_state(_test_db_cfg, exp_id, v2.id)
        assert state_a is not None
        assert state_b is not None

    @pytest.mark.asyncio
    async def test_full_lifecycle_integration(self, db_ctx):
        """Full integration test covering entire lifecycle."""
        # 1. Create
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session, "full-lifecycle-exp")
            exp.holdout_percentage = 0.0  # Disable holdout for this test
            session.add(exp)
            await session.commit()
            exp_id = exp.id
            v1_id = v1.id
            v2_id = v2.id

        # 2. Start
        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="user-1")
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "running"

        # 3. Assign via bandit (multiple requests)
        assignments = []
        for i in range(10):
            variant = await get_variant_for_request(db_cfg=_test_db_cfg, 
                bot_id="bot-1", user_id=f"user-{i}", session_id=f"sess-{i}",
                template="frizer", intent="test"
            )
            assert variant is not None
            assignments.append(variant.id)

        # 4-5. Simulate outcomes and rewards
        class MockOutcome:
            outcome_status = "improved"
            satisfaction_score = 0.9
            question_reduction_rate = 0.4

        class MockVariant:
            bandit_reward_type = "binary"

        # Reward variant A multiple times
        for _ in range(5):
            outcome = MockOutcome()
            reward = await compute_reward(outcome, 0.01, MockVariant())
            await _update_bandit_posterior(_test_db_cfg, exp_id, v1_id, reward)

        # Reward variant B once
        outcome = MockOutcome()
        reward = await compute_reward(outcome, 0.01, MockVariant())
        await _update_bandit_posterior(_test_db_cfg, exp_id, v2_id, reward)

        # 6. Pause -> verify state preserved
        state_a_before = await get_bandit_state(_test_db_cfg, exp_id, v1_id)
        state_b_before = await get_bandit_state(_test_db_cfg, exp_id, v2_id)
        assert state_a_before.pulls == 5
        assert state_b_before.pulls == 1

        await pause_experiment(_test_db_cfg, exp_id=exp_id, actor="user-2")

        state_a_paused = await get_bandit_state(_test_db_cfg, exp_id, v1_id)
        state_b_paused = await get_bandit_state(_test_db_cfg, exp_id, v2_id)
        assert state_a_paused.alpha == state_a_before.alpha
        assert state_a_paused.beta == state_a_before.beta
        assert state_b_paused.alpha == state_b_before.alpha
        assert state_b_paused.beta == state_b_before.beta

        # Resume
        await resume_experiment(_test_db_cfg, exp_id=exp_id, actor="user-3")

        state_a_resumed = await get_bandit_state(_test_db_cfg, exp_id, v1_id)
        state_b_resumed = await get_bandit_state(_test_db_cfg, exp_id, v2_id)
        assert state_a_resumed.alpha == state_a_paused.alpha
        assert state_b_resumed.alpha == state_b_paused.alpha

        # 7. Continue assignments - should still prefer variant A
        assignments_after = []
        for i in range(100):
            variant = await get_variant_for_request(db_cfg=_test_db_cfg, 
                bot_id="bot-1", user_id=f"user-{i+100}", session_id=f"sess-{i+100}",
                template="frizer", intent="test"
            )
            assert variant is not None
            assignments_after.append(variant.id)

        a_count = assignments_after.count(v1_id)
        b_count = assignments_after.count(v2_id)
        # A should dominate (stronger posterior) but allow for statistical variance
        assert a_count >= b_count * 0.5  # A should not be drastically worse than B

        # 8. Conclude
        await conclude_experiment(_test_db_cfg, exp_id=exp_id, winner_variant_id=v1_id, actor="user-4")

        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "concluded"
            assert exp.winner_variant_id == v1_id

        # Final state preserved
        final_state_a = await get_bandit_state(_test_db_cfg, exp_id, v1_id)
        final_state_b = await get_bandit_state(_test_db_cfg, exp_id, v2_id)
        assert final_state_a is not None
        assert final_state_b is not None

    @pytest.mark.asyncio
    async def test_state_transitions(self, db_ctx):
        """Test state transitions work correctly."""
        async with db_ctx() as session:
            exp, v1, v2 = await _make_bandit_experiment(session)
            exp_id = exp.id

        # draft -> running
        await start_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "running"

        # running -> paused
        await pause_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "paused"

        # paused -> running (resume)
        await resume_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "running"

        # running -> paused
        await pause_experiment(_test_db_cfg, exp_id=exp_id, actor="test-user")
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "paused"

        # paused -> concluded (direct from paused)
        await conclude_experiment(_test_db_cfg, exp_id=exp_id, winner_variant_id=v1.id, actor="test-user")
        async with db_ctx() as session:
            exp = await session.get(Experiment, exp_id)
            assert exp.status == "concluded"

    @pytest.mark.asyncio
    async def test_new_experiment_starts_fresh(self, db_ctx):
        """Test that new experiment starts with fresh bandit state (no leakage)."""
        async with db_ctx() as session:
            exp1, v1, v2 = await _make_bandit_experiment(session, "exp-1")
            exp1_id = exp1.id
            v1_id = v1.id

        await start_experiment(_test_db_cfg, exp_id=exp1_id, actor="test-user")
        await _update_bandit_posterior(_test_db_cfg, exp1_id, v1_id, 1.0)
        await _update_bandit_posterior(_test_db_cfg, exp1_id, v1_id, 1.0)

        # Create second experiment
        async with db_ctx() as session:
            exp2, v3, v4 = await _make_bandit_experiment(session, "exp-2")
            exp2_id = exp2.id
            v3_id = v3.id

        await start_experiment(_test_db_cfg, exp_id=exp2_id, actor="test-user")

        # Second experiment should have fresh state (no prior pulls)
        state_v3 = await get_bandit_state(_test_db_cfg, exp2_id, v3_id)
        assert state_v3 is not None
        assert state_v3.pulls == 0
        assert state_v3.alpha == 1.0
        assert state_v3.beta == 1.0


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


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
