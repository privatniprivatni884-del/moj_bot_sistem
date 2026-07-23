from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.handlers.guidance_owner import start_owner_wizard
from src.services.guidance import GuidanceSession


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


class TestOwnerWizard:
    @patch("src.handlers.guidance_owner.load_config")
    async def test_start_wizard(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await start_owner_wizard(mock_update, mock_context)
        assert mock_context.user_data["guidance"].active is True
        assert mock_context.user_data["guidance"].step == "add_service"
        mock_update.message.reply_text.assert_awaited_once()

    @patch("src.handlers.guidance_owner.load_config")
    async def test_add_service_valid(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "Šišanje 30 800"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert len(mock_context.user_data["guidance"].data["services"]) == 1
        assert mock_context.user_data["guidance"].data["services"][0]["name"] == "Šišanje"

    @patch("src.handlers.guidance_owner.load_config")
    async def test_add_service_invalid_format(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "losa komanda"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Neispravan format" in args

    @patch("src.handlers.guidance_owner.load_config")
    async def test_gotovo_advances_to_employees(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        mock_context.user_data["guidance"].data["services"] = []
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "ask_employees"

    async def test_wizard_ignored_when_inactive(self, mock_update, mock_context):
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", active=False, step="add_service")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is False

    async def test_wizard_ignored_no_session(self, mock_update, mock_context):
        mock_context.user_data = {}
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is False

    @patch("src.handlers.guidance_owner.load_config")
    async def test_set_hours_valid(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "pon 09:00 17:00"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].data["hours"] == [("pon", "09:00", "17:00")]

    @patch("src.handlers.guidance_owner.load_config")
    async def test_set_hours_gotovo_advances(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
        mock_context.user_data["guidance"].data["hours"] = [("pon", "09:00", "17:00")]
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "ask_locations"

    @patch("src.handlers.guidance_owner.load_config")
    async def test_set_hours_invalid_format(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "losa komanda"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Neispravan format" in args

    @patch("src.handlers.guidance_owner.load_config")
    async def test_set_hours_invalid_day(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "xyz 09:00 17:00"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nepoznat" in args

    @patch("src.handlers.guidance_owner.load_config")
    async def test_set_hours_invalid_time(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "pon 99:00 17:00"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Neispravno" in args

    @patch("src.handlers.guidance_owner.load_config")
    async def test_set_hours_start_after_end(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "pon 17:00 09:00"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        args = mock_update.message.reply_text.call_args[0][0]
        assert "pre završnog" in args

    @patch("src.handlers.guidance_owner.load_config")
    async def test_add_location_saves(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "Knez Mihailova 5"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_location")
        mock_context.user_data["guidance"].data["locations"] = []
        from src.handlers.guidance_owner import handle_wizard_input
        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert "Knez Mihailova 5" in mock_context.user_data["guidance"].data["locations"]
        args = mock_update.message.reply_text.call_args_list[0][0][0]
        assert "dodata" in args.lower()
