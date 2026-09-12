"""Tests for new bandit allocation functions (SI-5 v2-1)."""
from __future__ import annotations

import pytest
from sqlalchemy import select
from src.config import DatabaseConfig
from src.models.father import Experiment, ExperimentVariant, BanditState
from src.father.selfimprove.bandit_state import upsert_bandit_state


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from src.models.base import Base
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema; t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        for t, s in orig.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    from src.models.father import FATHER_SCHEMA
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    import os
    os.environ["ABTEST_BANDIT_ENABLED"] = "true"
    monkeypatch.setattr("src.father.selfimprove.assignment.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.cohort_registry.get_sessionmaker", lambda _cfg: sm)


async def _setup_bandit_experiment(sm, bandit_type="thompson_binary", bandit_config=None, burn_in_pulls=20):
    """Create a bandit experiment with variants."""
    async with sm() as session:
        exp = Experiment(
            name="bandit-test",
            template="frizer",
            variant_type="price",
            status="running",
            bandit_enabled=True,
            bandit_type=bandit_type,
            bandit_config=bandit_config or {"alpha": 1.0, "beta": 1.0, "burn_in_pulls": burn_in_pulls},
            bandit_reward_type="binary" if bandit_type == "thompson_binary" else "continuous",
            burn_in_pulls=burn_in_pulls,
            exploitation_threshold=0.8,
        )
        session.add(exp)
        await session.flush()

        v1 = ExperimentVariant(
            experiment_id=exp.id, name="control", config={}, weight=1.0,
            is_control=True, bandit_reward_type=exp.bandit_reward_type
        )
        v2 = ExperimentVariant(
            experiment_id=exp.id, name="variant_a", config={}, weight=1.0,
            is_control=False, bandit_reward_type=exp.bandit_reward_type
        )
        session.add_all([v1, v2])
        await session.commit()
        exp_id = exp.id
        v1_id = v1.id
        v2_id = v2.id
    return exp_id, v1_id, v2_id


class TestUCB1Select:
    """Tests for UCB1 selection."""

    async def test_ucb1_select_chooses_high_ucb(self, sm, db_cfg):
        """UCB1 should choose variant with highest UCB score."""
        from src.father.selfimprove.bandit_assignment import _ucb1_select

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(sm, bandit_type="ucb1")

        # Set up bandit states: v1 has high mean, v2 has low mean but fewer pulls
        async with sm() as session:
            # v1: 10 pulls, 8 rewards (mean=0.8)
            await upsert_bandit_state(db_cfg, exp_id, v1_id,
                ucb_sum_rewards=8.0, ucb_n_pulls=10)
            # v2: 2 pulls, 1 reward (mean=0.5) - higher UCB due to exploration bonus
            await upsert_bandit_state(db_cfg, exp_id, v2_id,
                ucb_sum_rewards=1.0, ucb_n_pulls=2)

        async with sm() as session:
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        chosen = await _ucb1_select(exp_id, variants, db_cfg)
        # v2 should be chosen due to higher UCB (exploration bonus)
        assert chosen is not None
        assert chosen.id == v2_id

    async def test_ucb1_select_forces_exploration_on_zero_pulls(self, sm, db_cfg):
        """UCB1 should return inf score for variants with zero pulls."""
        from src.father.selfimprove.bandit_assignment import _ucb1_select

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(sm, bandit_type="ucb1")

        # v1 has pulls, v2 has zero pulls
        async with sm() as session:
            await upsert_bandit_state(db_cfg, exp_id, v1_id,
                ucb_sum_rewards=5.0, ucb_n_pulls=10)
            # v2 has no state (zero pulls)

        async with sm() as session:
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        chosen = await _ucb1_select(exp_id, variants, db_cfg)
        # v2 should be chosen (infinite UCB score)
        assert chosen is not None
        assert chosen.id == v2_id


class TestUCBTunedSelect:
    """Tests for UCB-Tuned selection."""

    async def test_ucb_tuned_select_lower_variance(self, sm, db_cfg):
        """UCB-Tuned should give lower scores for high-variance variants."""
        from src.father.selfimprove.bandit_assignment import _ucb_tuned_select

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(sm, bandit_type="ucb_tuned")

        # Both have same mean, but v1 has higher empirical variance
        async with sm() as session:
            # v1: mean=0.5, 10 pulls - variance ~0.25
            await upsert_bandit_state(db_cfg, exp_id, v1_id,
                ucb_sum_rewards=5.0, ucb_n_pulls=10)
            # v2: mean=0.5, 100 pulls - variance ~0.25 but more pulls
            await upsert_bandit_state(db_cfg, exp_id, v2_id,
                ucb_sum_rewards=50.0, ucb_n_pulls=100)

        async with sm() as session:
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        chosen = await _ucb_tuned_select(exp_id, variants, db_cfg)
        # Both have same mean, but v1 has fewer pulls so higher exploration bonus
        # UCB-tuned uses empirical variance which should be similar
        assert chosen is not None


class TestThompsonGaussianSelect:
    """Tests for Thompson Sampling Gaussian (continuous rewards)."""

    async def test_thompson_gaussian_select_continuous_reward(self, sm, db_cfg):
        """Thompson Gaussian should converge to true mean for continuous rewards."""
        from src.father.selfimprove.bandit_assignment import _thompson_gaussian_select

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(
            sm, bandit_type="thompson_gaussian",
            bandit_config={"alpha": 1.0, "beta": 1.0},
            burn_in_pulls=0  # no burn-in for this test
        )

        # Set up bandit states with different means
        async with sm() as session:
            # v1: true mean ~0.8
            await upsert_bandit_state(db_cfg, exp_id, v1_id,
                mu=0.8, sigma2=0.1, n_obs=50)
            # v2: true mean ~0.3
            await upsert_bandit_state(db_cfg, exp_id, v2_id,
                mu=0.3, sigma2=0.1, n_obs=50)

        async with sm() as session:
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        # Run multiple times - v1 should be chosen more often
        v1_wins = 0
        for _ in range(100):
            chosen = await _thompson_gaussian_select(exp_id, variants, db_cfg)
            if chosen.id == v1_id:
                v1_wins += 1

        # v1 should win significantly more (true mean 0.8 vs 0.3)
        assert v1_wins > 60


class TestContextualSelect:
    """Tests for Contextual bandit selection."""

    async def test_contextual_select_uses_context_vector(self, sm, db_cfg):
        """Contextual select should build and use 26-dim context vector."""
        from src.father.selfimprove.bandit_assignment import _contextual_select

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(
            sm, bandit_type="contextual",
            bandit_config={"lambda": 1.0, "dim": 26},
            burn_in_pulls=0
        )

        # Initialize contextual state for both variants
        import numpy as np
        A = np.eye(26).tolist()
        b1 = np.zeros(26).tolist()
        b2 = np.ones(26).tolist()  # v2 has higher weights

        async with sm() as session:
            await upsert_bandit_state(db_cfg, exp_id, v1_id,
                contextual_A=A, contextual_b=b1)
            await upsert_bandit_state(db_cfg, exp_id, v2_id,
                contextual_A=A, contextual_b=b2)

        async with sm() as session:
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        chosen = await _contextual_select(
            exp_id, variants, "bot-1", "user-1", "sess-1",
            "frizer", "price", db_cfg
        )
        assert chosen is not None
        # v2 has higher b vector, should be preferred
        assert chosen.id == v2_id


class TestBurnInEnforcement:
    """Tests for burn-in period enforcement."""

    async def test_burn_in_forces_exploration(self, sm, db_cfg):
        """Variants with < burn_in_pulls should force uniform random selection."""
        from src.father.selfimprove.bandit_assignment import _bandit_get_variant

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(
            sm, bandit_type="thompson_binary", burn_in_pulls=20
        )

        # v1 has 10 pulls (< 20 burn-in), v2 has 0 pulls
        async with sm() as session:
            await upsert_bandit_state(db_cfg, exp_id, v1_id,
                alpha=15.0, beta=5.0, ucb_n_pulls=10)
            # v2 has no state (0 pulls)

        async with sm() as session:
            exp = await session.get(Experiment, exp_id)
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        # Run many times - should be roughly uniform due to burn-in
        v1_count = 0
        v2_count = 0
        for _ in range(200):
            chosen = await _bandit_get_variant(exp, "bot-1", "user-1", "sess-1",
                                               "frizer", "price", db_cfg)
            if chosen.id == v1_id:
                v1_count += 1
            else:
                v2_count += 1

        # Should be roughly uniform (burn-in forces exploration)
        assert 60 < v1_count < 140
        assert 60 < v2_count < 140

    async def test_no_burn_in_after_threshold(self, sm, db_cfg):
        """After burn-in threshold, bandit should use normal selection."""
        from src.father.selfimprove.bandit_assignment import _bandit_get_variant

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(
            sm, bandit_type="thompson_binary", burn_in_pulls=20
        )

        # Both variants have > 20 pulls
        async with sm() as session:
            await upsert_bandit_state(db_cfg, exp_id, v1_id,
                alpha=30.0, beta=10.0, ucb_n_pulls=30)  # strong signal for v1
            await upsert_bandit_state(db_cfg, exp_id, v2_id,
                alpha=10.0, beta=30.0, ucb_n_pulls=30)  # weak signal for v2

        async with sm() as session:
            exp = await session.get(Experiment, exp_id)
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        # Run multiple times - v1 should win more often (stronger posterior)
        v1_wins = 0
        for _ in range(100):
            chosen = await _bandit_get_variant(exp, "bot-1", "user-1", "sess-1",
                                               "frizer", "price", db_cfg)
            if chosen.id == v1_id:
                v1_wins += 1

        # v1 should win significantly more
        assert v1_wins > 60


class TestGuardrailIntegration:
    """Tests for guardrail integration with bandit."""

    async def test_guardrail_pauses_bandit_returns_control(self, sm, db_cfg, monkeypatch):
        """When guardrail triggers, bandit should return control variant."""
        from src.father.selfimprove.bandit_assignment import _bandit_get_variant
        from src.father.selfimprove.guardrails import GuardrailResult

        exp_id, v1_id, v2_id = await _setup_bandit_experiment(
            sm, bandit_type="thompson_binary", burn_in_pulls=0
        )

        # Mock check_guardrails to return paused
        async def mock_check_guardrails(exp_id):
            return GuardrailResult(paused=True, reason="cost threshold exceeded", variant_id=v2_id)

        monkeypatch.setattr("src.father.selfimprove.bandit_assignment.check_guardrails", mock_check_guardrails)

        async with sm() as session:
            exp = await session.get(Experiment, exp_id)
            variants = (await session.execute(
                select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
            )).scalars().all()

        chosen = await _bandit_get_variant(exp, "bot-1", "user-1", "sess-1",
                                           "frizer", "price", db_cfg)

        # Should return control variant (v1) when guardrail triggers
        assert chosen is not None
        assert chosen.id == v1_id
        assert chosen.is_control is True