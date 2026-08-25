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
    update.effective_user.first_name = "Test"
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot"}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg() -> MagicMock:
    cfg = MagicMock()
    cfg.bot.token = "test_token"
    cfg.bot.owner_id = 123
    return cfg


class TestStartHandler:
    @patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner"))
    @patch("src.bot.child.load_config")
    async def test_owner_sees_owner_menu(
        self, mock_load_config, mock_update, mock_context, mock_cfg
    ):
        mock_load_config.return_value = mock_cfg
        await start(mock_update, mock_context)
        args, kwargs = mock_update.message.reply_text.call_args
        assert "Ovaj bot vam pomaže" in args[0]
        # Check inline keyboard
        keyboard = kwargs["reply_markup"]
        assert keyboard.inline_keyboard[0][0].text == "🚀 Počni podešavanje"
        assert keyboard.inline_keyboard[0][0].callback_data == "start_wizard"
        assert mock_update.message.reply_text.call_count == 1

    @patch("src.bot.child.load_config")
    async def test_client_sees_client_menu(
        self, mock_load_config, mock_update, mock_context, mock_cfg
    ):
        mock_cfg.bot.owner_id = 456
        mock_load_config.return_value = mock_cfg
        await start(mock_update, mock_context)
        args, kwargs = mock_update.message.reply_text.call_args
        assert "Zakazati novi termin" in args[0]
        assert "Pregledati svoje buduće termine" in args[0]
        assert "Otkazati postojeći termin" in args[0]

    async def test_replies_ok(self, mock_update, mock_context):
        await health(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("OK")


class TestBuildApp:
    @patch("src.bot.child.load_config")
    def test_adds_start_handler(self, mock_load_config, mock_cfg):
        mock_load_config.return_value = mock_cfg

        app = build_app("test_bot")
        handlers = app.handlers.get(0, [])
        handler_names = [
            cmd for h in handlers if isinstance(h, CommandHandler) for cmd in h.commands
        ]
        assert "start" in handler_names
        assert "health" in handler_names

    @patch("src.bot.child.load_config")
    def test_uses_token_from_config(self, mock_load_config, mock_cfg):
        mock_cfg.bot.token = "secret_token_42"
        mock_load_config.return_value = mock_cfg

        app = build_app("test_bot")
        assert app.bot.token == "secret_token_42"
