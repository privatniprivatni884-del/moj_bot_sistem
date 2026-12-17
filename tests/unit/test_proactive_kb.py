from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.hooks import run_fallback_detection
from src.father.selfimprove.proactive_kb import (
    enqueue_proactive_kb,
    generate_answer,
    increment_question_counter,
    process_proactive_kb_queue,
)
from src.models.child import Owner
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
    monkeypatch.setattr("src.father.routes.fallback.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.counter.get_sessionmaker", lambda _cfg: sm)


async def _seed_owner(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()


async def test_increment_counter_atomic(sm, db_cfg):
    await _seed_owner(sm)
    count1 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    count2 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    assert count1 == 1
    assert count2 == 2


async def test_counter_separate_by_language(sm, db_cfg):
    await _seed_owner(sm)
    c1 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    c2 = await increment_question_counter("bot-1", "how much is haircut?", "price", "en", db_cfg)
    assert c1 == 1
    assert c2 == 1


async def test_counter_separate_by_intent(sm, db_cfg):
    await _seed_owner(sm)
    c1 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    c2 = await increment_question_counter("bot-1", "gde se nalazite?", "location", "sr", db_cfg)
    assert c1 == 1
    assert c2 == 1


async def test_enqueue_when_threshold_reached(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "2")
    await _seed_owner(sm)

    await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    c2 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    assert c2 == 2  # threshold reached

    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", c2, db_cfg)

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.bot_id == "bot-1"
        assert item.intent == "price"
        assert item.language == "sr"
        assert item.occurrence_count == 2


async def test_enqueue_deduplicates(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "2")
    await _seed_owner(sm)

    await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", 2, db_cfg)
    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", 3, db_cfg)  # duplicate

    async with sm() as session:
        count = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        assert len(count) == 1


async def test_generate_answer_context_first(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,llm,empty")
    await _seed_owner(sm)

    context = "Usluge: šišanje 500 RSD 30min\nLokacija: Bulevar 12"
    result = await generate_answer("koliko kosta sisanje?", "price", context, "context,llm,empty")
    assert result is not None
    assert "500" in result


async def test_generate_answer_llm_fallback(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,llm,empty")

    with patch("src.father.selfimprove.answer_generators.chat_completion", AsyncMock(return_value="CONFIDENCE: 0.9\nBojenje 1000 RSD")):
        result = await generate_answer("koliko kosta bojenje?", "price", "Usluge: šišanje 500 RSD", "context,llm,empty")
    assert result == "Bojenje 1000 RSD"


async def test_process_queue_creates_kb(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,empty")
    await _seed_owner(sm)

    # Seed bot config (enabled)
    async with sm() as session:
        from src.models.father import ProactiveKBConfig
        session.add(ProactiveKBConfig(bot_id="bot-1", config={"threshold": 5}, enabled=True))
        await session.commit()

    # Seed queue item
    async with sm() as session:
        session.add(ProactiveKBQueue(
            bot_id="bot-1",
            question_text="koliko kosta sisanje?",
            normalized_question="sr:price:koliko kosta sisanje",
            intent="price",
            language="sr",
            occurrence_count=3,
            status="pending",
        ))
        await session.commit()

    # Mock business context fetch
    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", fake_get_context)

    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["processed"] == 1
    assert stats["created"] == 1

    async with sm() as session:
        from src.models.child import KnowledgeBase
        kb = (await session.execute(select(KnowledgeBase).where(KnowledgeBase.question == "koliko kosta sisanje?"))).scalar_one()
        assert kb.answer == "Usluga šišanje kosta 500 RSD, trajanje 30 min"
        assert kb.proactive_source is True
        assert kb.answered is True


async def test_fallback_run_detection_enqueues_proactive_kb(sm, db_cfg, monkeypatch):
    """End-to-end: fallback _run_detection increments counter and enqueues proactive KB when threshold reached."""
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "2")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,empty")
    await _seed_owner(sm)

    # Seed bot config (enabled)
    async with sm() as session:
        from src.models.father import ProactiveKBConfig
        session.add(ProactiveKBConfig(bot_id="bot-1", config={"threshold": 5}, enabled=True))
        await session.commit()

    # Mock the business context to return a known service
    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", fake_get_context)

    # Mock create_or_bump_proposal to avoid DB connection attempts
    import src.father.selfimprove.proposals as proposals_module
    monkeypatch.setattr(proposals_module, "create_or_bump_proposal", AsyncMock(return_value=None))

    # First call - count = 1 (below threshold)
    await run_fallback_detection("bot-1", "koliko kosta sisanje?", "business context", db_cfg)

    async with sm() as session:
        from src.father.selfimprove.counter import QuestionCounter
        counter = (await session.execute(select(QuestionCounter))).scalar_one()
        assert counter.count == 1
        # Queue should be empty (below threshold)
        queue_count = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        assert len(queue_count) == 0

    # Second call - count = 2 (threshold reached, should enqueue)
    await run_fallback_detection("bot-1", "koliko kosta sisanje?", "business context", db_cfg)

    async with sm() as session:
        counter = (await session.execute(select(QuestionCounter))).scalar_one()
        assert counter.count == 2
        # Queue should have the item
        queue_items = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        assert len(queue_items) == 1
        assert queue_items[0].question_text == "koliko kosta sisanje?"
        assert queue_items[0].intent == "price"
        assert queue_items[0].occurrence_count == 2

    # Process the queue
    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["processed"] == 1
    assert stats["created"] == 1

    async with sm() as session:
        from src.models.child import KnowledgeBase
        kb = (await session.execute(select(KnowledgeBase).where(KnowledgeBase.question == "koliko kosta sisanje?"))).scalar_one()
        assert kb.answer == "Usluga šišanje kosta 500 RSD, trajanje 30 min"
        assert kb.proactive_source is True
        assert kb.answered is True

async def test_quality_gate_review_branch(sm, db_cfg, monkeypatch):
    """With gates on, a medium-confidence LLM answer goes to 'review' not auto-written."""
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_QUALITY_GATES", "true")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "llm,empty")
    await _seed_owner(sm)

    # Seed bot config (enabled)
    async with sm() as session:
        from src.models.father import ProactiveKBConfig
        session.add(ProactiveKBConfig(bot_id="bot-1", config={"threshold": 5}, enabled=True))
        await session.commit()

    async with sm() as session:
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="koliko kosta bojenje?",
            normalized_question="sr:price:koliko kosta bojenje",
            intent="price", language="sr", occurrence_count=3, status="pending",
        ))
        await session.commit()

    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", fake_get_context)
    monkeypatch.setattr(
        "src.father.selfimprove.answer_generators.chat_completion",
        AsyncMock(return_value="CONFIDENCE: 0.5\nBojenje kosta 1000 RSD"),
    )

    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["to_review"] == 1

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "review"
        assert item.confidence == 0.5
        assert item.generated_answer == "Bojenje kosta 1000 RSD"


async def test_process_queue_skips_disabled_bot(sm, db_cfg, monkeypatch):
    """Queue item for disabled bot should stay pending, not be processed."""
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,empty")
    await _seed_owner(sm)

    async with sm() as session:
        from src.models.father import ProactiveKBConfig
        session.add(ProactiveKBConfig(bot_id="bot-disabled", config={"threshold": 5}, enabled=False))
        session.add(ProactiveKBQueue(
            bot_id="bot-disabled",
            question_text="koliko kosta sisanje?",
            normalized_question="sr:price:koliko kosta sisanje",
            intent="price",
            language="sr",
            occurrence_count=3,
            status="pending",
        ))
        await session.commit()

    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", fake_get_context)

    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["processed"] == 0
    assert stats["created"] == 0

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "pending"


async def test_quality_gate_blocks_low_quality(sm, db_cfg, monkeypatch):
    """With quality gates enabled, low-quality answer goes to review and stores gate result."""
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_QUALITY_GATES", "true")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "llm,empty")
    await _seed_owner(sm)

    async with sm() as session:
        from src.models.father import ProactiveKBConfig
        session.add(ProactiveKBConfig(bot_id="bot-1", config={"threshold": 5}, enabled=True))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="ne znam šta je ovo",
            normalized_question="sr:price:ne znam šta je ovo",
            intent="price", language="sr", occurrence_count=3, status="pending",
        ))
        await session.commit()

    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", fake_get_context)
    monkeypatch.setattr(
        "src.father.selfimprove.answer_generators.chat_completion",
        AsyncMock(return_value="CONFIDENCE: 0.6\nNe znam"),
    )

    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["to_review"] >= 1

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "review"
        assert item.quality_gate_result is not None
        assert item.quality_gate_score is not None
