import numpy as np

from src.father.selfimprove.bandit_allocator import build_context_vector


async def test_build_context_vector(tmp_db_path):
    """Test context vector builder produces correct shape (26 features)."""
    from sqlalchemy.ext.asyncio import create_async_engine

    from src.config import DatabaseConfig
    from src.models.base import Base

    engine = create_async_engine(tmp_db_path, echo=False)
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
