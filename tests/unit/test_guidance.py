from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CallbackQueryHandler, CommandHandler

from src.handlers.guidance import (
    HELP_MENUS,
    cmd_help,
    help_callback_handler,
    help_handler,
)
from src.services.guidance import (
    GuidanceSession,
    end_guidance,
    is_guidance_active,
    start_guidance,
)


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 8855637769
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    return cfg


class TestGuidanceSession:
    def test_start_sets_active(self):
        ctx = MagicMock()
        ctx.user_data = {}
        start_guidance(ctx, "owner", "wizard", "welcome")
        session = ctx.user_data["guidance"]
        assert session.active is True
        assert session.role == "owner"
        assert session.step == "welcome"

    def test_end_deactivates(self):
        ctx = MagicMock()
        ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
        end_guidance(ctx)
        assert ctx.user_data["guidance"].active is False

    def test_is_active_returns_true_when_active(self):
        ctx = MagicMock()
        ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
        assert is_guidance_active(ctx) is True

    def test_is_active_returns_false_when_inactive(self):
        ctx = MagicMock()
        ctx.user_data = {}
        assert is_guidance_active(ctx) is False

    def test_is_active_returns_false_when_deactivated(self):
        ctx = MagicMock()
        s = GuidanceSession("owner", "wizard", step="done")
        s.active = False
        ctx.user_data = {"guidance": s}
        assert is_guidance_active(ctx) is False


class TestHelpHandler:
    @patch("src.handlers.guidance.resolve_role")
    async def test_owner_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "owner"
        await cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Šta želite da uradite?" in args

    @patch("src.handlers.guidance.resolve_role")
    async def test_employee_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "employee"
        await cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Šta želite?" in args

    @patch("src.handlers.guidance.resolve_role")
    async def test_client_help_menu(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "client"
        await cmd_help(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Kako vam mogu pomoći?" in args

    def test_help_menus_defined(self):
        assert "owner" in HELP_MENUS
        assert "employee" in HELP_MENUS
        assert "client" in HELP_MENUS

    def test_handler_registered(self):
        assert isinstance(help_handler, CommandHandler)
        assert isinstance(help_callback_handler, CallbackQueryHandler)

    @patch("src.handlers.guidance.resolve_role")
    async def test_owner_help_services_action(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "owner"
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "help:owner:services"
        mock_update.callback_query.from_user = MagicMock()
        mock_update.callback_query.from_user.id = 8855637769
        from src.handlers.guidance import handle_help_callback
        await handle_help_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_once()

    @patch("src.handlers.guidance.resolve_role")
    async def test_help_close(self, mock_role, mock_update, mock_context, mock_cfg):
        mock_role.return_value = "owner"
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "help_close"
        from src.handlers.guidance import handle_help_callback
        await handle_help_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with("Pomoć zatvorena.")


class TestGuidanceTextHandler:
    @patch("src.handlers.guidance.is_guidance_active")
    async def test_skips_when_inactive(self, mock_active, mock_update, mock_context):
        mock_active.return_value = False
        from src.handlers.guidance import handle_guidance_text
        await handle_guidance_text(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()
