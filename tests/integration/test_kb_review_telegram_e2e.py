"""End-to-end integration tests for the Godfather Telegram /kb_review flow (SI-3 v2 Tasks 13/15)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.models.child import KnowledgeBase, Owner
from src.models.father import KBReviewAudit, ProactiveKBQueue


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")


@pytest.fixture(autouse=True)
def _bind(app_db, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.kb_review.get_sessionmaker", lambda _cfg: app_db.sm)
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline.get_sessionmaker", lambda _cfg: app_db.sm)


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


def _make_context(owner_id: int = 42, db_cfg=None):
    ctx = MagicMock()
    ctx.application.bot_data = {"owner_id": owner_id, "db_cfg": db_cfg}
    ctx.user_data = {}
    return ctx


async def _seed_owner_and_item(app_db, **kwargs) -> int:
    async with app_db.sm() as session:
        owner = (await session.execute(select(Owner).where(Owner.telegram_id == 42))).scalar_one_or_none()
        if owner is None:
            session.add(Owner(telegram_id=42, name="Vlasnik"))
        item = ProactiveKBQueue(
            bot_id=kwargs.get("bot_id", "bot-e2e-tg"),
            question_text=kwargs.get("question_text", "koliko kosta bojenje?"),
            normalized_question=kwargs.get("normalized_question", "sr:price:koliko kosta bojenje"),
            intent=kwargs.get("intent", "price"),
            language=kwargs.get("language", "sr"),
            occurrence_count=kwargs.get("occurrence_count", 3),
            status=kwargs.get("status", "review"),
            confidence=kwargs.get("confidence", 0.8),
            generated_answer=kwargs.get("generated_answer", "Bojenje 1200 RSD"),
        )
        session.add(item)
        await session.commit()
    return item.id


@pytest.mark.asyncio
async def test_cmd_kb_review_lists_real_queue(app_db, db_cfg):
    from src.godfather.telegram.kb_review import cmd_kb_review

    item_id = await _seed_owner_and_item(app_db, bot_id="bot-e2e-tg")
    update = _make_update(user_id=42, text="/kb_review")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await cmd_kb_review(update, ctx)
    reply = update.message.reply_text.call_args[0][0]
    assert f"{item_id}." in reply
    assert "bot-e2e-tg" in reply
    assert "Bojenje 1200 RSD" in reply


@pytest.mark.asyncio
async def test_cmd_kb_review_status_filter(app_db, db_cfg):
    from src.godfather.telegram.kb_review import cmd_kb_review

    await _seed_owner_and_item(app_db, bot_id="bot-e2e-tg", status="review",
                               question_text="review q?",
                               normalized_question="sr:x:review q?")
    await _seed_owner_and_item(app_db, bot_id="bot-e2e-tg-2", status="failed",
                               question_text="failed q?",
                               normalized_question="sr:x:failed q?",
                               confidence=0.1)
    update = _make_update(user_id=42, text="/kb_review")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    ctx.args = ["failed"]
    await cmd_kb_review(update, ctx)
    reply = update.message.reply_text.call_args[0][0]
    assert "failed q?" in reply
    assert "review q?" not in reply


@pytest.mark.asyncio
async def test_kb_review_approve_writes_kb_and_audit(app_db, db_cfg):
    from src.godfather.telegram.kb_review import kb_review_callback

    item_id = await _seed_owner_and_item(app_db, bot_id="bot-e2e-tg",
                                         generated_answer="Bojenje 1200 RSD")
    update = _make_update(user_id=42, callback_data=f"kb_review:approve:{item_id}")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    update.callback_query.answer.assert_awaited_once()
    assert "Odobreno" in update.callback_query.message.reply_text.call_args[0][0]

    async with app_db.sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "approved"
        assert item.review_decision == "APPROVED"
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == item.id
        assert record.action == "APPROVED"
        assert record.old_values == {"answer": "Bojenje 1200 RSD"}
        assert record.new_values == {"answer": "Bojenje 1200 RSD"}
        kb = (await session.execute(select(KnowledgeBase))).scalar_one()
        assert kb.question == "koliko kosta bojenje?"
        assert kb.answer == "Bojenje 1200 RSD"
        assert kb.answered is True
        assert kb.proactive_source is True


@pytest.mark.asyncio
async def test_kb_review_requeue_transitions_and_audits(app_db, db_cfg):
    from src.godfather.telegram.kb_review import kb_review_callback

    item_id = await _seed_owner_and_item(app_db, bot_id="bot-e2e-tg",
                                         generated_answer="stari odgovor")
    update = _make_update(user_id=42, callback_data=f"kb_review:requeue:{item_id}")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    assert "Requeue" in update.callback_query.message.reply_text.call_args[0][0]

    async with app_db.sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "pending"
        assert item.review_decision == "REQUEUED"
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == item.id
        assert record.action == "REQUEUED"
        assert record.old_values == {"answer": "stari odgovor"}


@pytest.mark.asyncio
async def test_kb_review_callback_non_owner(app_db, db_cfg):
    from src.godfather.telegram.kb_review import kb_review_callback

    item_id = await _seed_owner_and_item(app_db, bot_id="bot-e2e-tg")
    update = _make_update(user_id=999, callback_data=f"kb_review:approve:{item_id}")
    ctx = _make_context(owner_id=42, db_cfg=db_cfg)
    await kb_review_callback(update, ctx)
    update.callback_query.answer.assert_awaited_once()
    assert "Nisi vlasnik" in update.callback_query.message.reply_text.call_args[0][0]

    async with app_db.sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.status == "review"
