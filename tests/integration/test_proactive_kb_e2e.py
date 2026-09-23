"""End-to-end integration tests for the proactive KB pipeline (SI-3 v2 Tasks 13/15)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.proactive_kb import (
    enqueue_proactive_kb,
    process_proactive_kb_queue,
)
from src.models.child import KnowledgeBase, Owner
from src.models.father import (
    KBQualityGateLog,
    ProactiveKBConfig,
    ProactiveKBQueue,
)


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")


@pytest.fixture(autouse=True)
def _bind(app_db, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline.get_sessionmaker", lambda _cfg: app_db.sm)
    monkeypatch.setattr("src.father.selfimprove.kb_review.get_sessionmaker", lambda _cfg: app_db.sm)


async def _seed_owner_and_config(app_db, bot_id: str) -> None:
    async with app_db.sm() as session:
        session.add(Owner(telegram_id=42, name="Vlasnik"))
        session.add(ProactiveKBConfig(bot_id=bot_id, config={"threshold": 5}, enabled=True))
        await session.commit()


async def _fake_context(bot_id):
    return "Usluge: šišanje 500 RSD 30min"


@pytest.mark.asyncio
async def test_pipeline_gates_on_routes_to_review_and_stores_gate_result(app_db, db_cfg, monkeypatch):
    bot_id = "bot-e2e-pipe-gate"
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "3")
    monkeypatch.setenv("PROACTIVE_KB_QUALITY_GATES", "true")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "llm,empty")
    await _seed_owner_and_config(app_db, bot_id)

    await enqueue_proactive_kb(bot_id, "koliko kosta bojenje?", "price", "sr", 3, db_cfg)

    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", _fake_context)
    monkeypatch.setattr(
        "src.father.selfimprove.answer_generators.chat_completion",
        AsyncMock(return_value="CONFIDENCE: 0.5\nBojenje kosta 1000 RSD"),
    )

    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["processed"] == 1
    assert stats["to_review"] == 1

    async with app_db.sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "review"
        assert item.confidence == 0.5
        assert item.generated_answer == "Bojenje kosta 1000 RSD"
        assert item.quality_gate_result is not None
        assert "overall" in item.quality_gate_result
        assert item.quality_gate_score is not None
        gate_logs = (await session.execute(
            select(KBQualityGateLog).where(KBQualityGateLog.queue_entry_id == item.id)
        )).scalars().all()
        assert len(gate_logs) >= 1
        assert all(g.gate_name in {"completeness", "consistency", "length_structure", "intent_alignment"} for g in gate_logs)


@pytest.mark.asyncio
async def test_pipeline_gates_off_auto_writes_kb(app_db, db_cfg, monkeypatch):
    bot_id = "bot-e2e-pipe-auto"
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "3")
    monkeypatch.setenv("PROACTIVE_KB_QUALITY_GATES", "false")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,empty")
    await _seed_owner_and_config(app_db, bot_id)

    await enqueue_proactive_kb(bot_id, "koliko kosta sisanje?", "price", "sr", 3, db_cfg)

    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", _fake_context)

    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["processed"] == 1
    assert stats["created"] == 1

    async with app_db.sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "done"
        kb = (await session.execute(select(KnowledgeBase).where(KnowledgeBase.question == "koliko kosta sisanje?"))).scalar_one()
        assert kb.answer == "Usluga šišanje kosta 500 RSD, trajanje 30 min"
        assert kb.proactive_source is True
        assert kb.answered is True


@pytest.mark.asyncio
async def test_pipeline_full_review_flow_writes_kb(app_db, db_cfg, monkeypatch):
    bot_id = "bot-e2e-pipe-full"
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "3")
    monkeypatch.setenv("PROACTIVE_KB_QUALITY_GATES", "true")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "llm,empty")
    await _seed_owner_and_config(app_db, bot_id)

    await enqueue_proactive_kb(bot_id, "koliko kosta bojenje?", "price", "sr", 3, db_cfg)

    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", _fake_context)
    monkeypatch.setattr(
        "src.father.selfimprove.answer_generators.chat_completion",
        AsyncMock(return_value="CONFIDENCE: 0.5\nBojenje kosta 1000 RSD"),
    )

    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["to_review"] == 1

    async with app_db.sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "review"
        item_id = item.id

    from src.godfather.telegram.kb_review import kb_review_callback

    update = MagicMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 42
    update.callback_query = MagicMock()
    update.callback_query.data = f"kb_review:approve:{item_id}"
    update.callback_query.answer = AsyncMock()
    update.callback_query.message = MagicMock()
    update.callback_query.message.reply_text = AsyncMock()
    ctx = MagicMock()
    ctx.application.bot_data = {"owner_id": 42, "db_cfg": db_cfg}
    ctx.user_data = {}
    await kb_review_callback(update, ctx)
    assert "Odobreno" in update.callback_query.message.reply_text.call_args[0][0]

    async with app_db.sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "approved"
        assert item.review_decision == "APPROVED"
        kb = (await session.execute(select(KnowledgeBase).where(KnowledgeBase.question == "koliko kosta bojenje?"))).scalar_one()
        assert kb.answer == "Bojenje kosta 1000 RSD"
        assert kb.answered is True
        assert kb.proactive_source is True
