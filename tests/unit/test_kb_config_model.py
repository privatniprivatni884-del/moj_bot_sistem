import pytest
from sqlalchemy import select

from src.models.father import ProactiveKBConfig, ProactiveKBQueue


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
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


async def test_proactive_kb_config_model(sm):
    async with sm() as session:
        session.add(ProactiveKBConfig(bot_id="bot-1", config={"threshold": 5}, enabled=True))
        await session.commit()
        row = (await session.execute(
            select(ProactiveKBConfig).where(ProactiveKBConfig.bot_id == "bot-1")
        )).scalar_one()
        assert row.bot_id == "bot-1"
        assert row.config == {"threshold": 5}
        assert row.enabled is True


async def test_queue_next_retry_at_column(sm):
    async with sm() as session:
        from datetime import datetime, timezone

        item = ProactiveKBQueue(
            bot_id="bot-1",
            question_text="koliko kosta sisanje?",
            normalized_question="sr:price:koliko kosta sisanje",
            intent="price",
            language="sr",
            occurrence_count=3,
            status="failed",
            next_retry_at=datetime.now(timezone.utc),
        )
        session.add(item)
        await session.commit()
        loaded = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.bot_id == "bot-1")
        )).scalar_one()
        assert loaded.next_retry_at is not None
        assert loaded.status == "failed"
