import pytest
import os
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.kb_staleness import kb_staleness_check, invalidate_on_price_change
from src.father.selfimprove.proactive_kb import enqueue_proactive_kb
from src.models.child import Owner, KnowledgeBase
from src.models.father import FATHER_SCHEMA, ProactiveKBQueue, BotRegistry


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from src.models.base import Base
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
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
    monkeypatch.setattr("src.father.selfimprove.proactive_kb.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "2")
    monkeypatch.setenv("PROACTIVE_KB_ELIGIBLE_INTENTS", "price,location,schedule,other")


async def _seed_staleness(sm):
    """Seed owner, bot registry, and a stale KB entry."""
    async with sm() as session:
        owner = Owner(telegram_id=123, name="Vlasnik")
        session.add(owner)
        await session.flush()
        session.add(BotRegistry(
            bot_id="bot-1",
            token_encrypted="test_token",
            owner_telegram_id=123,
            template="frizer",
            is_active=True,
        ))
        # Stale KB: valid_until expired (naive datetime)
        session.add(KnowledgeBase(
            owner_id=owner.id,
            question="koliko kosta sisanje?",
            answer="Sisanje 500 RSD",
            answered=True,
            proactive_source=True,
            valid_until=datetime.now() - timedelta(days=10),
            last_verified_at=datetime.now() - timedelta(days=400),
        ))
        # Fresh KB: valid_until in future
        session.add(KnowledgeBase(
            owner_id=owner.id,
            question="koliko kosta bojenje?",
            answer="Bojenje 1000 RSD",
            answered=True,
            proactive_source=True,
            valid_until=datetime.now() + timedelta(days=10),
            last_verified_at=datetime.now(),
        ))
        await session.commit()


async def test_kb_staleness_check_requeues_expired(sm, db_cfg):
    await _seed_staleness(sm)

    result = await kb_staleness_check(db_cfg)
    assert result["requeued"] == 1

    async with sm() as session:
        items = (await session.execute(
            select(ProactiveKBQueue)
        )).scalars().all()
        # Only the stale one should be requeued
        assert len(items) == 1
        assert items[0].question_text == "koliko kosta sisanje?"
        assert items[0].intent == "other"
        assert items[0].occurrence_count == 999


async def test_invalidate_on_price_change(sm, db_cfg):
    async with sm() as session:
        owner = Owner(telegram_id=123, name="Vlasnik")
        session.add(owner)
        await session.flush()
        session.add(BotRegistry(
            bot_id="bot-1",
            token_encrypted="test_token",
            owner_telegram_id=123,
            template="frizer",
            is_active=True,
        ))
        # KB referencing "sisanje" service
        session.add(KnowledgeBase(
            owner_id=owner.id,
            question="koliko kosta sisanje?",
            answer="Sisanje kosta 500 RSD",
            answered=True,
            proactive_source=True,
        ))
        # KB not referencing "sisanje"
        session.add(KnowledgeBase(
            owner_id=owner.id,
            question="koliko kosta bojenje?",
            answer="Bojenje kosta 1000 RSD",
            answered=True,
            proactive_source=True,
        ))
        await session.commit()

    result = await invalidate_on_price_change(db_cfg, owner.id, "sisanje", 600.0)
    assert result == 1

    async with sm() as session:
        kbs = (await session.execute(
            select(KnowledgeBase).where(KnowledgeBase.owner_id == owner.id)
        )).scalars().all()
        for kb in kbs:
            if "sisanje" in kb.question.lower() or "sisanje" in kb.answer.lower():
                assert kb.answered is False
                assert kb.last_verified_at is None
            else:
                assert kb.answered is True

    # Check queue was created for the invalidated one
    async with sm() as session:
        items = (await session.execute(
            select(ProactiveKBQueue)
        )).scalars().all()
        assert len(items) == 1
        assert items[0].question_text == "koliko kosta sisanje?"
        assert items[0].intent == "price"
