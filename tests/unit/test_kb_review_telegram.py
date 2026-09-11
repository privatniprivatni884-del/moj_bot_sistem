"""Godfather Telegram /kb_review command tests (SI-3 v2 Task 6)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.config import DatabaseConfig
from src.models.father import FATHER_SCHEMA


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.kb_review.get_sessionmaker", lambda _cfg: sm)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_update(user_id: int = 42, text: str = "", callback_data: str = ""):
    update = MagicMock()
    update.effective_user = MagicMock()
    update.effective_user.id = user_id
    update.message = MagicMock()
    update.message.text = text
    update.message.reply_text = AsyncMock()
    update.callback_query = MagicMock()
    update.callback_query.data = callback_data
    update.callback_query.answer = AsyncMock()
    update.callback_query.message = MagicMock()
    update.callback_query.message.reply_text = AsyncMock()
    return update


def _make_context(owner_id: int = 42, db_cfg=None, user_data=None):
    ctx = MagicMock()
    ctx.application.bot_data = {"owner_id": owner_id, "db_cfg": db_cfg}
    ctx.user_data = user_data if user_data is not None else {}
    return ctx


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_fmt_review_queue_renders_items():
    from src.father.selfimprove.kb_review import format_review_queue

    items = [
        {"item_id": 1, "bot_id": "frizer-001", "question": "koliko kosta bojenje",
         "intent": "price", "confidence": 0.62, "generated_answer": "Bojenje 1200 RSD"},
    ]
    text, count = format_review_queue(items)
    assert count == 1
    assert "frizer-001" in text
    assert "0.62" in text
    assert "Bojenje 1200 RSD" in text


def test_fmt_review_queue_empty():
    from src.father.selfimprove.kb_review import format_review_queue

    text, count = format_review_queue([])
    assert count == 0
    assert "Nema" in text


@pytest.mark.asyncio
async def test_cmd_kb_review_requires_owner(sm, db_cfg):
    from src.godfather.telegram.kb_review import cmd_kb_review

    update = _make_update(user_id=999, text="/kb_review")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await cmd_kb_review(update, ctx)
    update.message.reply_text.assert_awaited_once()
    assert "Nisi vlasnik" in update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_cmd_kb_review_with_queue(sm, db_cfg):
    from src.godfather.telegram.kb_review import cmd_kb_review
    from src.models.child import Owner
    from src.models.father import ProactiveKBQueue

    async with sm() as session:
        session.add(Owner(telegram_id=42, name="Vlasnik"))
        session.add(ProactiveKBQueue(
            bot_id="frizer-001", question_text="koliko kosta bojenje?",
            normalized_question="sr:price:koliko kosta bojenje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.62,
            generated_answer="Bojenje 1200 RSD",
        ))
        await session.commit()

    update = _make_update(user_id=42, text="/kb_review")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await cmd_kb_review(update, ctx)
    reply = update.message.reply_text.call_args[0][0]
    assert "frizer-001" in reply
    assert "1200" in reply


@pytest.mark.asyncio
async def test_kb_review_callback_approve(sm, db_cfg):
    from src.godfather.telegram.kb_review import kb_review_callback
    from src.models.child import Owner
    from src.models.father import ProactiveKBQueue

    async with sm() as session:
        session.add(Owner(telegram_id=42, name="Vlasnik"))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="test q?",
            normalized_question="sr:test:test q?",
            intent="test", language="sr", occurrence_count=1,
            status="review", confidence=0.8,
            generated_answer="test answer",
        ))
        await session.commit()

    update = _make_update(user_id=42, callback_data="kb_review:approve:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    update.callback_query.answer.assert_awaited_once()
    text = update.callback_query.message.reply_text.call_args[0][0]
    assert "Odobreno" in text


@pytest.mark.asyncio
async def test_kb_review_callback_reject(sm, db_cfg):
    from src.godfather.telegram.kb_review import kb_review_callback
    from src.models.child import Owner
    from src.models.father import ProactiveKBQueue

    async with sm() as session:
        session.add(Owner(telegram_id=42, name="Vlasnik"))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="test q?",
            normalized_question="sr:test:test q?",
            intent="test", language="sr", occurrence_count=1,
            status="review", confidence=0.8,
            generated_answer="test answer",
        ))
        await session.commit()

    update = _make_update(user_id=42, callback_data="kb_review:reject:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    update.callback_query.answer.assert_awaited_once()
    text = update.callback_query.message.reply_text.call_args[0][0]
    assert "Odbijeno" in text


@pytest.mark.asyncio
async def test_kb_review_callback_non_owner(sm, db_cfg):
    from src.godfather.telegram.kb_review import kb_review_callback

    update = _make_update(user_id=999, callback_data="kb_review:approve:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    update.callback_query.answer.assert_awaited_once()
    text = update.callback_query.message.reply_text.call_args[0][0]
    assert "Nisi vlasnik" in text
