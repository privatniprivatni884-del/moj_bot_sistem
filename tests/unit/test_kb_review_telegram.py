"""Godfather Telegram /kb_review command tests (SI-3 v2 Task 6)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.config import DatabaseConfig


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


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


# ---------------------------------------------------------------------------
# Filters, requeue / details, pagination, audit trail
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_cmd_kb_review_status_filter(sm, db_cfg):
    from src.godfather.telegram.kb_review import cmd_kb_review
    from src.models.father import ProactiveKBQueue

    async with sm() as session:
        session.add_all([
            ProactiveKBQueue(
                bot_id="bot-1", question_text="review q?",
                normalized_question="sr:x:review q?", intent="x", language="sr",
                occurrence_count=1, status="review", confidence=0.5,
                generated_answer="review answer",
            ),
            ProactiveKBQueue(
                bot_id="bot-2", question_text="failed q?",
                normalized_question="sr:x:failed q?", intent="x", language="sr",
                occurrence_count=1, status="failed", confidence=0.1,
                generated_answer="failed answer",
            ),
        ])
        await session.commit()

    update = _make_update(user_id=42, text="/kb_review")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    ctx.args = ["failed"]
    await cmd_kb_review(update, ctx)
    reply = update.message.reply_text.call_args[0][0]
    assert "failed q?" in reply
    assert "review q?" not in reply


@pytest.mark.asyncio
async def test_cmd_kb_review_bot_filter(sm, db_cfg):
    from src.godfather.telegram.kb_review import cmd_kb_review
    from src.models.father import ProactiveKBQueue

    async with sm() as session:
        session.add_all([
            ProactiveKBQueue(
                bot_id="bot-1", question_text="bot1 q?",
                normalized_question="sr:x:bot1 q?", intent="x", language="sr",
                occurrence_count=1, status="review", confidence=0.5,
                generated_answer="bot1 answer",
            ),
            ProactiveKBQueue(
                bot_id="bot-2", question_text="bot2 q?",
                normalized_question="sr:x:bot2 q?", intent="x", language="sr",
                occurrence_count=1, status="review", confidence=0.5,
                generated_answer="bot2 answer",
            ),
        ])
        await session.commit()

    update = _make_update(user_id=42, text="/kb_review")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    ctx.args = ["review", "bot-1"]
    await cmd_kb_review(update, ctx)
    reply = update.message.reply_text.call_args[0][0]
    assert "bot1 q?" in reply
    assert "bot2 q?" not in reply


@pytest.mark.asyncio
async def test_cmd_kb_review_pagination(sm, db_cfg):
    from src.godfather.telegram.kb_review import cmd_kb_review, kb_review_callback
    from src.models.father import ProactiveKBQueue

    async with sm() as session:
        session.add_all([
            ProactiveKBQueue(
                bot_id=f"bot-{i}", question_text=f"q-{i}?",
                normalized_question=f"sr:x:q-{i}?", intent="x", language="sr",
                occurrence_count=1, status="review", confidence=0.5,
                generated_answer=f"a-{i}",
            )
            for i in range(12)
        ])
        await session.commit()

    update = _make_update(user_id=42, text="/kb_review")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    ctx.args = ["limit=5"]
    await cmd_kb_review(update, ctx)
    reply = update.message.reply_text.call_args[0][0]
    assert "Strana 1 od 3" in reply

    page_update = _make_update(user_id=42, callback_data="kb_review:page:2")
    page_update.callback_query.edit_message_text = AsyncMock()
    page_ctx = _make_context(owner_id=42, db_cfg=db_cfg, user_data=ctx.user_data)
    await kb_review_callback(page_update, page_ctx)
    page_update.callback_query.answer.assert_awaited_once()
    reply2 = page_update.callback_query.edit_message_text.call_args[0][0]
    assert "Strana 2 od 3" in reply2


@pytest.mark.asyncio
async def test_kb_review_callback_requeue(sm, db_cfg):
    from sqlalchemy import select

    from src.godfather.telegram.kb_review import kb_review_callback
    from src.models.child import Owner
    from src.models.father import KBReviewAudit, ProactiveKBQueue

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

    update = _make_update(user_id=42, callback_data="kb_review:requeue:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    text = update.callback_query.message.reply_text.call_args[0][0]
    assert "Requeue" in text

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "pending"
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == item.id
        assert record.action == "REQUEUED"
        assert record.old_values == {"answer": "test answer"}


@pytest.mark.asyncio
async def test_kb_review_callback_details(sm, db_cfg):
    from datetime import datetime, timedelta, timezone

    from src.godfather.telegram.kb_review import kb_review_callback
    from src.models.father import ProactiveKBQueue

    async with sm() as session:
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="test q?",
            normalized_question="sr:test:test q?",
            intent="test", language="sr", occurrence_count=1,
            status="review", confidence=0.8,
            generated_answer="test answer",
            quality_gate_result="PARTIAL", quality_gate_score=0.6,
            review_sla_due=datetime.now(timezone.utc) - timedelta(hours=4),
        ))
        await session.commit()

    update = _make_update(user_id=42, callback_data="kb_review:details:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    update.callback_query.answer.assert_awaited_once()
    text = update.callback_query.message.reply_text.call_args[0][0]
    assert "test q?" in text
    assert "test answer" in text
    assert "0.80" in text
    assert "PARTIAL" in text
    assert "0.60" in text
    assert "SLA: red" in text


@pytest.mark.asyncio
async def test_kb_review_callback_approve_writes_audit(sm, db_cfg):
    from sqlalchemy import select

    from src.godfather.telegram.kb_review import kb_review_callback
    from src.models.child import Owner
    from src.models.father import KBReviewAudit, ProactiveKBQueue

    async with sm() as session:
        session.add(Owner(telegram_id=42, name="Vlasnik"))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="test q?",
            normalized_question="sr:test:test q?",
            intent="test", language="sr", occurrence_count=1,
            status="review", confidence=0.8,
            generated_answer="old answer",
        ))
        await session.commit()

    update = _make_update(user_id=42, callback_data="kb_review:approve:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "approved"
        assert item.review_decision == "APPROVED"
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == 1
        assert record.action == "APPROVED"
        assert record.reviewer_id is not None
        assert record.old_values == {"answer": "old answer"}
        assert record.new_values == {"answer": "old answer"}


@pytest.mark.asyncio
async def test_kb_review_callback_reject_writes_audit(sm, db_cfg):
    from sqlalchemy import select

    from src.godfather.telegram.kb_review import kb_review_callback
    from src.models.child import Owner
    from src.models.father import KBReviewAudit, ProactiveKBQueue

    async with sm() as session:
        session.add(Owner(telegram_id=42, name="Vlasnik"))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="test q?",
            normalized_question="sr:test:test q?",
            intent="test", language="sr", occurrence_count=1,
            status="review", confidence=0.8,
            generated_answer="old answer",
        ))
        await session.commit()

    update = _make_update(user_id=42, callback_data="kb_review:reject:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "rejected"
        assert item.review_decision == "REJECTED"
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == 1
        assert record.action == "REJECTED"
        assert record.reviewer_id is not None
        assert record.old_values == {"answer": "old answer"}
        assert record.new_values is None


@pytest.mark.asyncio
async def test_kb_review_edit_writes_audit(sm, db_cfg):
    from sqlalchemy import select

    from src.godfather.telegram.kb_review import (
        kb_review_edit_handler,
        kb_review_edit_text_handler,
    )
    from src.models.child import Owner
    from src.models.father import KBReviewAudit, ProactiveKBQueue

    async with sm() as session:
        session.add(Owner(telegram_id=42, name="Vlasnik"))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="test q?",
            normalized_question="sr:test:test q?",
            intent="test", language="sr", occurrence_count=1,
            status="review", confidence=0.8,
            generated_answer="old answer",
        ))
        await session.commit()

    edit_update = _make_update(user_id=42, callback_data="kb_review:edit:1")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_edit_handler(edit_update, ctx)
    assert ctx.user_data.get("kb_edit_id") == 1

    text_update = _make_update(user_id=42, text="Novi odgovor")
    await kb_review_edit_text_handler(text_update, ctx)

    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.generated_answer == "Novi odgovor"
        assert item.status == "approved"
        assert item.review_decision == "EDITED"
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == 1
        assert record.action == "EDITED"
        assert record.old_values == {"answer": "old answer"}
        assert record.new_values == {"answer": "Novi odgovor"}
