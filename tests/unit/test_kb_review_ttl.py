from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.proactive_kb import expire_old_reviews
from src.models.father import FATHER_SCHEMA, ProactiveKBQueue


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


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.review_ops.get_sessionmaker", lambda _cfg: sm)


async def _seed(sm):
    async with sm() as session:
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="staro pitanje?",
            normalized_question="sr:price:staro pitanje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.5,
            generated_answer="Odgovor",
            created_at=datetime.now() - timedelta(days=10),
        ))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="sveze pitanje?",
            normalized_question="sr:price:sveze pitanje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.6,
            generated_answer="Odgovor2",
            created_at=datetime.now(),
        ))
        await session.commit()


async def test_expire_old_reviews(sm, db_cfg):
    await _seed(sm)
    expired = await expire_old_reviews(db_cfg, ttl_days=7)
    assert expired == 1
    async with sm() as session:
        items = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        by_q = {i.question_text: i for i in items}
        assert by_q["staro pitanje?"].status == "failed"
        assert by_q["staro pitanje?"].error_message == "Review TTL expired"
        assert by_q["staro pitanje?"].retry_count == 3
        assert by_q["sveze pitanje?"].status == "review"
