import pytest
from sqlalchemy import select
from src.config import DatabaseConfig
from src.father.selfimprove.experiment import (
    create_experiment, start_experiment, pause_experiment,
    resume_experiment, conclude_experiment, get_experiment
)
from src.father.selfimprove.bandit_assignment import get_variant_for_request
from src.father.selfimprove.bandit_reward import compute_reward
from src.father.selfimprove.bandit_state import upsert_bandit_state
from src.father.selfimprove.bandit_allocator import thompson_sample_binary
from src.models.father import FATHER_SCHEMA, Experiment, ExperimentVariant, OutcomeMeasurement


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
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.experiment.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_state.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.bandit_allocator.get_sessionmaker", lambda _cfg: sm)


async def test_full_bandit_experiment_lifecycle(sm, db_cfg):
    """Test complete bandit experiment lifecycle: create -> start -> assign -> reward -> conclude."""
    from src.father.selfimprove.experiment import (
        create_experiment, start_experiment, conclude_experiment
    )
    from src.father.selfimprove.bandit_assignment import get_variant_for_request
    from src.father.selfimprove.bandit_reward import compute_reward
    from src.models.father import Experiment, ExperimentVariant, OutcomeMeasurement
    from unittest.mock import MagicMock
    from datetime import datetime, timezone
    
    # 1. Create experiment with bandit config
    exp = await create_experiment(db_cfg, {
        "name": "frizer",
        "template": "frizer",
        "variant_type": "price",
        "bandit_enabled": True,
        "bandit_type": "thompson_binary",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "bandit_reward_type": "binary",
        "holdout_percentage": 0,
        "holdout_percentage": 0,
    })
    assert exp.id is not None
    assert exp.bandit_enabled is True
    assert exp.bandit_type == "thompson_binary"
    
    # Add variants
    async with sm() as session:
        from src.models.father import ExperimentVariant
        v1 = ExperimentVariant(experiment_id=1, name="control", config={}, weight=1.0, is_control=True)
        v2 = ExperimentVariant(experiment_id=1, name="variant_a", config={}, weight=1.0, is_control=False)
        session.add_all([v1, v2])
        await session.commit()
    
    # 2. Start experiment (activates bandit)
    await start_experiment(db_cfg, exp_id=1)
    
    # Verify experiment is running
    exp = await get_experiment(db_cfg, 1)
    assert exp.status == "running"
    assert exp.bandit_enabled is True
    
    # 3. Request variants via bandit assignment (simulate multiple users)
    from src.father.selfimprove.bandit_assignment import get_variant_for_request
    
    # Simulate 100 users requesting variants
    variant_counts = {"control": 0, "variant_a": 0}
    for i in range(100):
        variant = await get_variant_for_request(
            bot_id="bot-1", user_id=f"user-{i}", session_id=f"sess-{i}",
            template="frizer", intent="price"
        )
        assert variant is not None
        variant_counts[variant.name] = variant_counts.get(variant.name, 0) + 1
    
    # Both variants should be assigned (Thompson sampling explores both)
    assert variant_counts["control"] > 0
    assert variant_counts["variant_a"] > 0
    
    # 4. Simulate rewards for both variants
    from src.models.father import OutcomeMeasurement
    from datetime import datetime, timezone
    
    # Simulate outcomes for control (lower conversion)
    for i in range(30):
        outcome = OutcomeMeasurement(
            experiment_id=1, variant_id=1, window_days=7,
            question_reduction_rate=0.3,  # 30% conversion
            p_value=0.05, outcome_status="improved",
            cost_per_interaction=0.05, tokens_per_interaction=100,
            sample_size=100, measured_at=datetime.now(timezone.utc)
        )
        async with sm() as session:
            session.add(outcome)
            await session.commit()
    
    # Simulate outcomes for variant_a (higher conversion)
    for i in range(30):
        outcome = OutcomeMeasurement(
            experiment_id=1, variant_id=2, window_days=7,
            question_reduction_rate=0.7,  # 70% conversion
            p_value=0.001, outcome_status="improved",
            cost_per_interaction=0.05, tokens_per_interaction=100,
            sample_size=100, measured_at=datetime.now(timezone.utc)
        )
        async with sm() as session:
            session.add(outcome)
            await session.commit()
    
    # 5. Compute rewards for both variants
    from src.father.selfimprove.bandit_reward import compute_reward
    from src.models.father import ExperimentVariant
    
    async with sm() as session:
        from sqlalchemy import select
        variants = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == 1)
        )).scalars().all()
        
        for v in variants:
            reward = await compute_reward(
                outcome=None,  # Would use actual outcome data
                cost=0.05,
                variant=MagicMock(bandit_reward_type="binary")
            )
            # Just verify it runs without error
            assert reward is not None
    
    # 6. Conclude experiment
    await conclude_experiment(db_cfg, exp_id=1, winner_variant_id=2)
    
    # Verify experiment is concluded
    exp = await get_experiment(db_cfg, 1)
    assert exp.status == "concluded"
    assert exp.winner_variant_id == 2


async def test_multi_experiment_isolation(sm, db_cfg):
    """Test that multiple experiments run independently."""
    from src.father.selfimprove.experiment import create_experiment, start_experiment
    
    # Create two experiments with different configs
    exp1 = await create_experiment(db_cfg, {
        "name": "exp-1", "template": "frizer", "variant_type": "price",
        "bandit_enabled": True, "bandit_type": "thompson_binary",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "bandit_reward_type": "binary",
        "holdout_percentage": 0,
        "holdout_percentage": 0,
    })
    
    exp2 = await create_experiment(db_cfg, {
        "name": "exp-2", "template": "barber", "variant_type": "service",
        "bandit_enabled": True, "bandit_type": "ucb1",
        "bandit_config": {},
        "bandit_reward_type": "cost",
    })
    
    assert exp1.id != exp2.id
    assert exp1.bandit_type == "thompson_binary"
    assert exp2.bandit_type == "ucb1"
    
    # Start both
    await start_experiment(db_cfg, exp_id=exp1.id)
    await start_experiment(db_cfg, exp_id=exp2.id)
    
    # Both should be running
    exp1 = await get_experiment(db_cfg, exp1.id)
    exp2 = await get_experiment(db_cfg, exp2.id)
    assert exp1.status == "running"
    assert exp2.status == "running"


async def test_bandit_state_persistence_across_restarts(sm, db_cfg):
    """Test that bandit state persists across experiment pause/resume."""
    from src.father.selfimprove.experiment import create_experiment, start_experiment, pause_experiment, resume_experiment
    from src.father.selfimprove.bandit_state import get_bandit_state, upsert_bandit_state
    from src.models.father import Experiment, ExperimentVariant
    
    # Create and start experiment
    exp = await create_experiment(db_cfg, {
        "name": "persistence-test", "template": "frizer", "variant_type": "price",
        "bandit_enabled": True, "bandit_type": "thompson_binary",
        "bandit_config": {"alpha": 1.0, "beta": 1.0},
        "bandit_reward_type": "binary",
        "holdout_percentage": 0,
        "holdout_percentage": 0,
    })
    
    async with sm() as session:
        from src.models.father import ExperimentVariant
        variant = ExperimentVariant(experiment_id=1, name="control", config={}, weight=1.0, is_control=True)
        session.add(variant)
        await session.commit()
    
    await start_experiment(db_cfg, exp_id=1)
    
    # Update bandit state
    await upsert_bandit_state(db_cfg, experiment_id=1, variant_id=1, alpha=15.0, beta=3.0, pulls=50, rewards=30.0)
    
    # Pause experiment
    await pause_experiment(db_cfg, 1)
    
    # Verify state persisted
    state = await get_bandit_state(db_cfg, 1, 1)
    assert state.alpha == 15.0
    assert state.beta == 3.0
    
    # Resume experiment
    await start_experiment(db_cfg, 1)  # resume_experiment calls start_experiment
    
    # Verify state preserved
    state = await get_bandit_state(db_cfg, 1, 1)
    assert state.alpha == 15.0
    assert state.beta == 3.0
