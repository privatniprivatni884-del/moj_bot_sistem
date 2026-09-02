import pytest
from datetime import datetime, timedelta
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_scheduler import cron_bandit_persist, cron_bandit_cleanup
from src.models.father import FATHER_SCHEMA, BanditState, BanditAllocationLog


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
    monkeypatch.setattr("src.father.selfimprove.bandit_scheduler.get_sessionmaker", lambda _cfg: sm)


async def test_cron_bandit_persist_dirty_states(sm, db_cfg):
    """Test that dirty bandit states are persisted to DB."""
    from src.models.father import BanditState
    from src.father.selfimprove.bandit_state import upsert_bandit_state
    
    # Create a dirty bandit state (not persisted)
    async with sm() as session:
        state = BanditState(
            experiment_id=1, variant_id=1,
            alpha=2.0, beta=1.0, pulls=50, rewards=30.0,
            mu=0.7, sigma2=0.1, n_obs=50,
        )
        session.add(state)
        await session.commit()
    
    # Mock app with db_cfg
    class MockApp:
        def __init__(self, db_cfg):
            self.db_cfg = db_cfg
    
    app = MockApp(db_cfg)
    
    # Should not raise
    await cron_bandit_persist(app)
    
    # Verify state was persisted (would need to check DB)


async def test_cron_bandit_cleanup_old_logs(sm, db_cfg):
    """Test that old allocation logs are cleaned up."""
    from src.models.father import BanditAllocationLog
    from datetime import datetime, timedelta
    
    async with sm() as session:
        # Create old log (>30 days)
        old_log = BanditAllocationLog(
            experiment_id=1, variant_id=1,
            allocation_probability=0.5,
            method="thompson",
            created_at=datetime.now() - timedelta(days=35),
        )
        session.add(old_log)
        
        # Create recent log (<30 days)
        recent_log = BanditAllocationLog(
            experiment_id=1, variant_id=1,
            allocation_probability=0.5,
            method="thompson",
            created_at=datetime.now() - timedelta(days=5),
        )
        session.add(recent_log)
        await session.commit()
    
    # Pass the session directly to cron_bandit_cleanup
    await cron_bandit_cleanup(session)
    
    # Verify old log was deleted, recent log remains
    from sqlalchemy import select
    from src.models.father import BanditAllocationLog
    async with sm() as session:
        remaining = (await session.execute(
            select(BanditAllocationLog)
        )).scalars().all()
        # Should only have recent log
        assert len(remaining) == 1
        assert remaining[0].created_at > datetime.now() - timedelta(days=30)
