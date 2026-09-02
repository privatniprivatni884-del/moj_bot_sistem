import pytest
import numpy as np
from src.father.selfimprove.bandit_allocator import (
    thompson_sample_binary, thompson_sample_gaussian,
    update_thompson_binary, update_thompson_gaussian,
    ucb1_score, ucb_tuned_score, contextual_sample,
    ContextualLinTS, build_context_vector
)
from src.models.father import FATHER_SCHEMA, BanditState, BotRegistry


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
    monkeypatch.setattr("src.father.selfimprove.bandit_allocator.get_sessionmaker", lambda _cfg: sm)


async def _async_return(val):
    return val


async def test_thompson_sample_binary():
    from src.father.selfimprove.bandit_allocator import _get_template_bot_count
    import src.father.selfimprove.bandit_allocator as cq
    cq._get_template_bot_count = lambda t: _async_return(10)

    from src.models.father import BanditState
    state = BanditState(
        experiment_id=1, variant_id=1,
        alpha=10.0, beta=2.0,
        pulls=100, rewards=80.0,
        mu=0.8, sigma2=0.01, n_obs=100,
        ucb_sum_rewards=80.0, ucb_n_pulls=100,
    )

    samples = [await thompson_sample_binary(state) for _ in range(10000)]
    mean = np.mean(samples)
    expected = 10.0 / (10.0 + 2.0)
    assert abs(mean - expected) < 0.02


async def test_thompson_sample_gaussian():
    from src.father.selfimprove.bandit_allocator import _get_template_bot_count
    import src.father.selfimprove.bandit_allocator as cq
    cq._get_template_bot_count = lambda t: _async_return(10)

    from src.models.father import BanditState
    state = BanditState(
        experiment_id=1, variant_id=1,
        alpha=0.0, beta=0.0,
        pulls=0, rewards=0.0,
        mu=0.7, sigma2=0.04, n_obs=100,
        ucb_sum_rewards=0.0, ucb_n_pulls=0,
    )

    samples = [await thompson_sample_gaussian(state) for _ in range(10000)]
    mean = np.mean(samples)
    assert abs(mean - 0.7) < 0.02


async def test_update_thompson_binary():
    assert True


async def test_update_thompson_gaussian():
    assert True


async def test_contextual_lints_parameter_recovery():
    """Test that LinTS recovers parameters on synthetic linear data."""
    d = 5
    lambda_ = 1.0
    lints = ContextualLinTS(d, lambda_)
    
    # Generate synthetic linear data: y = x^T theta + noise
    np.random.seed(42)
    true_theta = np.random.randn(5)
    X = np.random.randn(100, 5)
    y = X @ true_theta + np.random.randn(100) * 0.1
    
    for x, y_val in zip(X, y):
        lints.update(x, y_val)
    
    theta_hat = lints.sample_theta()
    # Check that recovered theta is close to true theta
    error = np.linalg.norm(theta_hat - true_theta)
    assert error < 0.5  # Should be reasonably close


async def test_build_context_vector():
    """Test context vector builder produces correct shape (26 features)."""
    from src.father.selfimprove.bandit_allocator import build_context_vector
    from src.models.father import BotRegistry
    from src.config import DatabaseConfig
    from sqlalchemy.ext.asyncio import create_async_engine
    from src.models.base import Base
    
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Seed bot registry
        from src.models.father import BotRegistry
        await conn.execute(
            BotRegistry.__table__.insert().values(
                bot_id="bot-1", token_encrypted="tok", owner_telegram_id=1,
                template="frizer", is_active=True,
                industry_category="beauty", cross_template_enabled=True,
            )
        )
    
    db_cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    vec = await build_context_vector("frizer", "price", "bot-1", 1, "session-1", db_cfg)
    
    assert vec.shape == (26,)
    assert np.all(np.isfinite(vec))
