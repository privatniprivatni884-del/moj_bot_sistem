from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.handlers.questions import (
    _members_of,
    _owner_message,
    escalate_question,
    handle_kb_caching,
    handle_question_reply,
    kb_caching_handler,
    owner_markup,
    question_reply_handler,
)
from src.models.child import BotQuestion, KnowledgeBase


def _make_session(*execute_results, get_question=None):
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.__aexit__ = AsyncMock(return_value=False)
    if execute_results:
        session.execute = AsyncMock(side_effect=execute_results)
    session.get = AsyncMock(return_value=get_question)
    session.commit = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()
    return session


def _result_owner(owner):
    r = MagicMock()
    r.scalar_one_or_none.return_value = owner
    return r


def _result_scalars(rows):
    r = MagicMock()
    r.scalars.return_value.all.return_value = rows
    return r


def _question(status="pending", normalized="sta radite", client_id=10, members=None):
    q = MagicMock(spec=BotQuestion)
    q.id = 1
    q.owner_id = 1
    q.question = "Šta radite?"
    q.status = status
    q.source = "escalation"
    q.client_telegram_id = client_id
    q.client_name = "Petar"
    q.normalized_text = normalized
    q.context_text = "Usluge: Sisanje\nRadno vreme: 9-17"
    q.member_json = json.dumps(members or [{"telegram_id": client_id, "name": "Petar"}])
    return q


def _ctx(sm, user_data=None):
    ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    ctx.bot_data = {"_bot_id": "test-bot", "_sessionmaker": sm, "_owner_id": 123}
    ctx.user_data = user_data if user_data is not None else {}
    return ctx


def _user(client_id=10):
    u = MagicMock()
    u.id = client_id
    u.full_name = "Petar"
    return u


class TestEscalateQuestion:
    @pytest.mark.asyncio
    async def test_creates_pending_question_and_sends_event(self):
        owner = MagicMock()
        owner.id = 1
        session = _make_session(
            _result_owner(owner),
            _result_scalars([]),
            _result_scalars([]),
        )
        session.refresh = AsyncMock()
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)

        with patch("src.handlers.questions.send_event_to_father") as mock_event:
            ok = await escalate_question(ctx, _user(), "Šta radite?", {"context": "ctx"})

        assert ok is True
        added = session.add.call_args[0][0]
        assert isinstance(added, BotQuestion)
        assert added.status == "pending"
        assert added.source == "escalation"
        assert added.client_telegram_id == 10
        assert added.client_name == "Petar"
        assert added.normalized_text == "sta radite"
        session.commit.assert_awaited_once()
        mock_event.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_throttles_per_client(self):
        owner = MagicMock()
        owner.id = 1
        today = [
            _question(status="asked"),
            _question(status="asked"),
            _question(status="asked"),
        ]
        session = _make_session(_result_owner(owner), _result_scalars(today), _result_scalars([]))
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)

        with patch("src.handlers.questions.send_event_to_father") as mock_event:
            ok = await escalate_question(ctx, _user(), "Šta radite?", {})

        assert ok is False
        session.add.assert_not_called()
        mock_event.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_caps_open_questions_per_bot(self):
        owner = MagicMock()
        owner.id = 1
        open_qs = [
            _question(status="pending"),
            _question(status="asked"),
            _question(status="pending"),
            _question(status="asked"),
            _question(status="pending"),
        ]
        session = _make_session(_result_owner(owner), _result_scalars([]), _result_scalars(open_qs))
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)

        with patch("src.handlers.questions.send_event_to_father"):
            ok = await escalate_question(ctx, _user(), "Šta radite?", {})

        assert ok is False
        session.add.assert_not_called()

    @pytest.mark.asyncio
    async def test_groups_existing_open_question(self):
        owner = MagicMock()
        owner.id = 1
        existing = _question(normalized="sta radite", members=[{"telegram_id": 5, "name": "Ana"}])
        session = _make_session(_result_owner(owner), _result_scalars([]), _result_scalars([existing]))
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)

        with patch("src.handlers.questions.send_event_to_father") as mock_event:
            ok = await escalate_question(ctx, _user(), "Šta radite?", {})

        assert ok is True
        session.add.assert_not_called()
        members = json.loads(existing.member_json)
        assert {m["telegram_id"] for m in members} == {5, 10}
        session.commit.assert_awaited_once()
        mock_event.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_returns_false_without_session(self):
        ctx = _ctx(None)
        assert await escalate_question(ctx, _user(), "Pitanje", {}) is False

    @pytest.mark.asyncio
    async def test_owner_does_not_self_escalate(self):
        owner = MagicMock()
        owner.id = 1
        session = _make_session(
            _result_owner(owner),
            _result_scalars([]),
            _result_scalars([]),
        )
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)

        with patch("src.handlers.questions.send_event_to_father") as mock_event:
            ok = await escalate_question(ctx, _user(client_id=123), "Šta radite?", {})

        assert ok is False
        session.add.assert_not_called()
        mock_event.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_returns_false_without_owner_in_db(self):
        session = _make_session(_result_owner(None))
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)
        assert await escalate_question(ctx, _user(), "Pitanje", {}) is False


class TestOwnerMessage:
    def test_includes_client_name_and_context(self):
        q = _question()
        msg = _owner_message(q, q.context_text)
        assert "Petar" in msg
        assert "Šta radite?" in msg
        assert "Usluge" in msg

    def test_counts_group_members(self):
        q = _question(members=[{"telegram_id": 1, "name": "A"}, {"telegram_id": 2, "name": "B"}])
        msg = _owner_message(q, "")
        assert "još 1 klijent" in msg

    def test_owner_markup_has_two_buttons(self):
        markup = owner_markup(7)
        assert isinstance(markup, InlineKeyboardMarkup)
        flat = [b for row in markup.to_dict()["inline_keyboard"] for b in row]
        assert len(flat) == 2
        assert flat[0]["callback_data"] == "q:reply:7:single"
        assert flat[1]["callback_data"] == "q:reply:7:group"


class TestMembersOf:
    def test_parses_member_json(self):
        q = MagicMock(spec=BotQuestion)
        q.member_json = json.dumps([{"telegram_id": 1, "name": "A"}, {"telegram_id": 2, "name": "B"}])
        q.client_telegram_id = 1
        assert [m["telegram_id"] for m in _members_of(q)] == [1, 2]

    def test_falls_back_to_primary_client(self):
        q = MagicMock(spec=BotQuestion)
        q.member_json = "not json"
        q.client_telegram_id = 42
        q.client_name = "Marko"
        assert _members_of(q) == [{"telegram_id": 42, "name": "Marko"}]


class TestReplyHandler:
    def _update(self, user_id=123, data="q:reply:1:single"):
        cb = MagicMock()
        cb.data = data
        cb.answer = AsyncMock()
        cb.edit_message_text = AsyncMock()
        update = MagicMock(spec=Update)
        update.callback_query = cb
        update.effective_user = MagicMock()
        update.effective_user.id = user_id
        return update, cb

    @pytest.mark.asyncio
    async def test_sets_reply_target(self):
        q = _question(status="pending")
        session = _make_session(get_question=q)
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)
        update, cb = self._update()

        await handle_question_reply(update, ctx)

        target = ctx.user_data["_reply_target"]
        assert target["question_id"] == 1
        assert target["mode"] == "single"
        assert target["expires_at"] > datetime.now(timezone.utc)
        cb.edit_message_text.assert_awaited_once()
        cb.answer.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_ignores_non_owner(self):
        update, cb = self._update(user_id=999)
        ctx = _ctx(MagicMock())

        await handle_question_reply(update, ctx)

        cb.answer.assert_not_called()
        assert "_reply_target" not in ctx.user_data

    @pytest.mark.asyncio
    async def test_rejects_answered_question(self):
        q = _question(status="answered")
        session = _make_session(get_question=q)
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)
        update, cb = self._update()

        await handle_question_reply(update, ctx)

        assert "_reply_target" not in ctx.user_data
        cb.edit_message_text.assert_awaited_once_with("Ovo pitanje više nije aktivno.")

    def test_handler_is_callback_query_handler(self):
        assert isinstance(question_reply_handler, CallbackQueryHandler)


class TestKbCachingHandler:
    def _update(self, data="q:kb:1"):
        cb = MagicMock()
        cb.data = data
        cb.answer = AsyncMock()
        cb.edit_message_text = AsyncMock()
        update = MagicMock(spec=Update)
        update.callback_query = cb
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        return update, cb

    @pytest.mark.asyncio
    async def test_saves_answer_to_kb(self):
        q = _question()
        answer = MagicMock()
        answer.answer = "Radimo od 9 do 17."
        answer_result = MagicMock()
        answer_result.scalar_one_or_none.return_value = answer
        session = _make_session(answer_result, get_question=q)
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)
        update, cb = self._update()

        await handle_kb_caching(update, ctx)

        added = session.add.call_args[0][0]
        assert isinstance(added, KnowledgeBase)
        assert added.question == "Šta radite?"
        assert added.answer == "Radimo od 9 do 17."
        assert added.answered is True
        session.commit.assert_awaited_once()
        cb.edit_message_text.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_answer_does_not_save(self):
        answer_result = MagicMock()
        answer_result.scalar_one_or_none.return_value = None
        session = _make_session(answer_result, get_question=_question())
        sm = MagicMock(return_value=session)
        ctx = _ctx(sm)
        update, cb = self._update()

        await handle_kb_caching(update, ctx)

        session.add.assert_not_called()

    def test_handler_is_callback_query_handler(self):
        assert isinstance(kb_caching_handler, CallbackQueryHandler)
