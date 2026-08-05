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
        msg = MagicMock(spec=Message)
        msg.text = "Koji je danas dan?"
        update = MagicMock(spec=Update)
        update.message = msg
        update.effective_user = user
        return update

    @pytest.fixture
    def mock_context(self):
        ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        ctx.bot_data = {"_bot_id": "test-bot"}
        ctx.user_data = {}
        return ctx

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_calls_father_and_replies(self, mock_client_cls, mock_update, mock_context):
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

        await handle_fallback(mock_update, mock_context)

        mock_client.post.assert_called_once()
        assert mock_update.message.reply_text.called

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_silent_on_connection_error(self, mock_client_cls, mock_update, mock_context):
        import httpx

        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(side_effect=httpx.ConnectError("connection refused"))
        mock_client_cls.return_value = mock_client

        await handle_fallback(mock_update, mock_context)

        assert not mock_update.message.reply_text.called

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_silent_on_non_200(self, mock_client_cls, mock_update, mock_context):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client

        await handle_fallback(mock_update, mock_context)

        assert not mock_update.message.reply_text.called

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_empty_text_ignored(self, mock_client_cls, mock_update, mock_context):
        mock_update.message.text = ""
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client_cls.return_value = mock_client

        await handle_fallback(mock_update, mock_context)

        assert not mock_client.post.called
