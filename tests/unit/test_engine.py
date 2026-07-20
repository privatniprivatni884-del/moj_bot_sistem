from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update
from telegram.ext import CommandHandler

from src.bot.child import build_app, health, start


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock(spec=Update)
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    return MagicMock()


class TestStartHandler:
    async def test_replies_ziv_sam(self, mock_update, mock_context):
        await start(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("\u017div sam")

    async def test_replies_ok(self, mock_update, mock_context):
        await health(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("OK")


class TestBuildApp:
    @patch("src.bot.child.load_config")
    def test_adds_start_handler(self, mock_load_config):
        mock_cfg = MagicMock()
        mock_cfg.bot.token = "test_token"
        mock_cfg.bot.owner_id = 1
        mock_load_config.return_value = mock_cfg

        app = build_app("test_bot")
        handlers = app.handlers.get(0, [])
        handler_names = [cmd for h in handlers if isinstance(h, CommandHandler) for cmd in h.commands]
        assert "start" in handler_names
        assert "health" in handler_names

    @patch("src.bot.child.load_config")
    def test_uses_token_from_config(self, mock_load_config):
        mock_cfg = MagicMock()
        mock_cfg.bot.token = "secret_token_42"
        mock_cfg.bot.owner_id = 1
        mock_load_config.return_value = mock_cfg

        app = build_app("test_bot")
        assert app.bot.token == "secret_token_42"
