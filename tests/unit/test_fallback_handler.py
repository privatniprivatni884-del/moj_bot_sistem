from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Message, Update, User
from telegram.ext import ContextTypes

from src.handlers.fallback import fallback_handler, handle_fallback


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
    @pytest.fixture
    def mock_update(self):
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
    def mock_context(self):
        ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        ctx.bot_data = {"_bot_id": "test-bot", "_sessionmaker": None}
        ctx.user_data = {}
        return ctx

    @pytest.fixture
    def mock_cfg(self):
        cfg = MagicMock()
        cfg.bot.owner_id = 999
        return cfg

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
    async def test_skips_owner(self, mock_client_cls, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = mock_cfg.bot.owner_id
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        await handle_fallback(mock_update, mock_context)

        assert not mock_client.post.called
        assert not mock_update.message.reply_text.called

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
