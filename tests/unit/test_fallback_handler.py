from __future__ import annotations

from unittest.mock import ANY, AsyncMock, MagicMock, patch

import pytest
from telegram import Message, Update, User
from telegram.ext import ContextTypes

from src.handlers.fallback import fallback_handler, handle_fallback


@pytest.fixture
def mock_update():
    user = MagicMock(spec=User)
    user.id = 12345
    user.full_name = "Petar"
    msg = MagicMock(spec=Message)
    msg.text = "Koji je danas dan?"
    update = MagicMock(spec=Update)
    update.message = msg
    update.effective_user = user
    return update


@pytest.fixture
def mock_context():
    ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    ctx.bot_data = {"_bot_id": "test-bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 999
    return cfg


class TestFallbackHandlerRegistration:
    def test_handler_is_message_handler(self):
        from telegram.ext import MessageHandler

        assert isinstance(fallback_handler, MessageHandler)

    def test_handler_filters_text_no_commands(self):
        from telegram.ext import filters

        f = fallback_handler.filters
        assert isinstance(f, filters.BaseFilter)
        assert "TEXT" in str(f)
        assert "COMMAND" in str(f)


class TestHandleFallback:
    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_calls_father_with_auth_and_sender(
        self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(
            return_value={
                "type": "answer",
                "text": "Danas je 30. jul 2026.",
            }
        )
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            await handle_fallback(mock_update, mock_context)

        mock_client.post.assert_called_once()
        kwargs = mock_client.post.call_args
        assert kwargs[1]["headers"]["X-API-Key"] == "test-key"
        payload = kwargs[1]["json"]
        assert payload["sender_id"] == 12345
        assert payload["sender_name"] == "Petar"
        assert payload["role"] == "client"
        assert mock_update.message.reply_text.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_replies_short_copy_on_connection_error(
        self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg
    ):
        import httpx

        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(side_effect=httpx.ConnectError("connection refused"))
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        await handle_fallback(mock_update, mock_context)

        assert mock_update.message.reply_text.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_replies_short_copy_on_non_200(
        self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        await handle_fallback(mock_update, mock_context)

        assert mock_update.message.reply_text.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_empty_text_ignored(self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.message.text = ""
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        await handle_fallback(mock_update, mock_context)

        assert not mock_client.post.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_logs_unmet_demand(self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg):
        log_mock = AsyncMock()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "OK"})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=log_mock):
            await handle_fallback(mock_update, mock_context)

        log_mock.assert_awaited_once()

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_escalates_unknown_question(
        self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(
            return_value={
                "type": "unknown",
                "text": "Nemam te informacije",
                "escalate": True,
                "context": "Usluge: Sisanje",
            }
        )
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.questions.escalate_question", new=AsyncMock(return_value=True)):
            await handle_fallback(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with(
            "Prosleđujem vaše pitanje vlasniku, javićemo se. 🙌"
        )

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_no_escalation_without_escalate_flag(
        self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(
            return_value={"type": "unknown", "text": "Trenutno ne mogu da odgovorim."}
        )
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.questions.escalate_question", new=AsyncMock()) as mock_esc:
            await handle_fallback(mock_update, mock_context)

        mock_esc.assert_not_awaited()
        mock_update.message.reply_text.assert_awaited_once_with("Trenutno ne mogu da odgovorim.")

    async def test_sends_help_enabled_in_payload(self, mock_context):
        from unittest.mock import AsyncMock, MagicMock

        from src.handlers.fallback import handle_fallback

        update = MagicMock()
        update.message = MagicMock()
        update.message.text = "koliko kosta sisanje?"
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        update.message.reply_text = AsyncMock()

        mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
        mock_context.user_data = {"help_enabled": False}

        with patch(
            "src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()
        ), patch("src.handlers.fallback.load_config") as mock_cfg, patch(
            "src.handlers.fallback.httpx.AsyncClient"
        ) as mock_client:
            mock_cfg.return_value.bot.owner_id = 999
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {"type": "answer", "text": "odgovor"}
            mock_client.return_value.__aenter__.return_value.post.return_value = resp
            await handle_fallback(update, mock_context)

        sent_json = mock_client.return_value.__aenter__.return_value.post.call_args.kwargs["json"]
        assert sent_json["help_enabled"] is False


class TestSenderRole:
    async def test_owner(self):
        from src.handlers.fallback import _resolve_role

        assert await _resolve_role(999, 999, None) == "owner"

    async def test_client_without_sessionmaker(self):
        from src.handlers.fallback import _resolve_role

        assert await _resolve_role(123, 999, None) == "client"

    async def test_employee_detected_via_db(self):
        from src.handlers.fallback import _resolve_role

        sm = MagicMock()
        context_manager = AsyncMock()
        session = AsyncMock()
        context_manager.__aenter__.return_value = session
        sm.return_value = context_manager
        result = MagicMock()
        result.scalars.return_value.first.return_value = MagicMock()
        session.execute = AsyncMock(return_value=result)

        assert await _resolve_role(123, 999, sm) == "employee"
        session.execute.assert_awaited_once()

    async def test_client_on_db_error(self):
        from src.handlers.fallback import _resolve_role

        sm = MagicMock(side_effect=RuntimeError("boom"))

        assert await _resolve_role(123, 999, sm) == "client"


class TestOwnerNotSkipped:
    async def test_owner_reaches_father(self):
        """Owner slobodan tekst MORA stici do father fallback-a (ne preskace se)."""
        from src.handlers.fallback import handle_fallback

        update = MagicMock()
        update.message = MagicMock()
        update.message.text = "kako da podesim raspored?"
        update.effective_user = MagicMock()
        update.effective_user.id = 999
        update.message.reply_text = AsyncMock()

        context = MagicMock()
        context.bot_data = {"_bot_id": "config", "_sessionmaker": None}

        with patch(
            "src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()
        ), patch("src.handlers.fallback.load_config") as mock_cfg, patch(
            "src.handlers.fallback.httpx.AsyncClient"
        ) as mock_client:
            mock_cfg.return_value.bot.owner_id = 999
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {"type": "answer", "text": "Pomoc: /setup"}
            mock_client.return_value.__aenter__.return_value.post.return_value = resp
            await handle_fallback(update, context)

        mock_client.return_value.__aenter__.return_value.post.assert_awaited_once()
        sent_json = mock_client.return_value.__aenter__.return_value.post.call_args.kwargs["json"]
        assert sent_json["role"] == "owner"


class TestOwnerNotification:
    @pytest.fixture
    def notify_context(self, mock_context, mock_cfg):
        mock_context.bot_data["_owner_id"] = mock_cfg.bot.owner_id
        mock_context.bot = AsyncMock()
        return mock_context

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_notifies_owner_when_answer(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "Danas je lep dan."})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, notify_context)

        sent = notify_context.bot.send_message.await_args
        assert sent.kwargs["chat_id"] == 999
        assert "Koji je danas dan?" in sent.kwargs["text"]
        assert notify_context.bot.send_message.await_count == 1

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_skips_notification_for_owner_message(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_update.effective_user.id = mock_cfg.bot.owner_id
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "Pomoc: /setup"})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, notify_context)

        assert not notify_context.bot.send_message.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_notifies_owner_when_escalation_fails(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(
            return_value={"type": "unknown", "text": "Nemam te informacije", "escalate": True}
        )
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with (
            patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()),
            patch("src.handlers.questions.escalate_question", new=AsyncMock(return_value=False)),
        ):
            await handle_fallback(mock_update, notify_context)

        assert notify_context.bot.send_message.await_count == 1

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_no_notification_when_escalated(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(
            return_value={"type": "unknown", "text": "Nemam te informacije", "escalate": True}
        )
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with (
            patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()),
            patch("src.handlers.questions.escalate_question", new=AsyncMock(return_value=True)),
        ):
            await handle_fallback(mock_update, notify_context)

        assert not notify_context.bot.send_message.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_notifies_owner_on_connection_error(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        import httpx

        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(side_effect=httpx.ConnectError("refused"))
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, notify_context)

        assert notify_context.bot.send_message.await_count == 1

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_owner_notice_throttled_per_client_day(
        self, mock_client_cls, mock_load, mock_update, mock_cfg
    ):
        from src.handlers.fallback import MAX_OWNER_NOTICES_PER_CLIENT_DAY

        session = AsyncMock()
        session.scalar = AsyncMock(return_value=MAX_OWNER_NOTICES_PER_CLIENT_DAY)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm

        ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        ctx.bot_data = {
            "_bot_id": "test-bot",
            "_sessionmaker": sm,
            "_owner_id": mock_cfg.bot.owner_id,
        }
        ctx.bot = AsyncMock()
        mock_load.return_value = mock_cfg
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "OK"})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, ctx)

        assert not ctx.bot.send_message.called
        assert not session.commit.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_owner_notice_marks_demand_and_commits(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=0)
        demand = MagicMock()
        demand.is_notified = False
        result = MagicMock()
        result.scalars.return_value.first.return_value = demand
        session.execute = AsyncMock(return_value=result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm
        notify_context.bot_data["_sessionmaker"] = sm

        mock_load.return_value = mock_cfg
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "OK"})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, notify_context)

        notify_context.bot.send_message.assert_awaited_once_with(
            chat_id=mock_cfg.bot.owner_id, text=ANY
        )
        assert demand.is_notified is True
        session.commit.assert_awaited_once()
