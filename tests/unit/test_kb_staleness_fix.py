from datetime import datetime, timedelta, timezone

import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.kb_staleness import kb_staleness_check
from src.models.child import KnowledgeBase, Owner
from src.models.father import FATHER_SCHEMA, BotRegistry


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
    monkeypatch.setattr("src.father.selfimprove.kb_staleness.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "2")
    monkeypatch.setenv("PROACTIVE_KB_ELIGIBLE_INTENTS", "price,location,schedule,other")
    monkeypatch.setenv("PROACTIVE_KB_KB_VALIDITY_DAYS", "1")


async def test_stale_kb_is_deactivated_after_requeue(sm, db_cfg):
    async with sm() as session:
        owner = Owner(telegram_id=123, name="Vlasnik")
        session.add(owner)
        await session.flush()
        session.add(BotRegistry(
            bot_id="bot-1", token_encrypted="tok", owner_telegram_id=123,
            template="frizer", is_active=True,
        ))
        session.add(KnowledgeBase(
            owner_id=owner.id, question="koliko kosta bojenje",
            answer="Bojenje 1200 RSD", answered=True,
            valid_until=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1),
        ))
        await session.commit()

    result = await kb_staleness_check(db_cfg)
    assert result["requeued"] == 1

    async with sm() as session:
        kb = (await session.execute(
            __import__("sqlalchemy").select(KnowledgeBase)
        )).scalars().first()
        assert kb.answered is False
