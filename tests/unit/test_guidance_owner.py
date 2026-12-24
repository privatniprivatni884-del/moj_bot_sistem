from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.decorators.owner_check import require_owner
from src.handlers.guidance_owner import cmd_setup, start_owner_wizard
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
    # F3.5 alignment: "_bot_id" infra ("config") — bot put čita SAMO DB keš
    # (toml fallback uklonjen); ovi testi ne testiraju bot config put.
    ctx.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    cfg.bot.base_currency = "RSD"
    cfg.bot.display_currency = "RSD"
    cfg.bot.currency_rate = None
    cfg.bot.language = "sr"
    return cfg


class TestOwnerWizard:
    @patch("src.handlers.guidance_owner.load_config")
    @patch("src.handlers.guidance_owner.list_templates", return_value=[])
    async def test_start_wizard(self, mock_templates, mock_load, mock_update, mock_context, mock_cfg):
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
    async def test_gotovo_advances_to_employees(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        mock_context.user_data["guidance"].data["services"] = []
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "ask_employees"

    async def test_wizard_ignored_when_inactive(self, mock_update, mock_context):
        mock_context.user_data["guidance"] = GuidanceSession(
            "owner", "wizard", active=False, step="add_service"
        )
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
        args = mock_update.message.reply_text.call_args[0][0]
        assert "dodata" in args.lower()

    @patch("src.handlers.guidance_owner.load_config")
    async def test_add_service_invalid_price(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "Šišanje 30 abc"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Trajanje" in args

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_step_ask_employees_yes(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "da"
        mock_context.user_data["guidance"] = GuidanceSession(
            "owner", "wizard", step="ask_employees"
        )
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "add_employee"
        assert mock_context.user_data["guidance"].data["employees"] == []

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_step_ask_employees_no(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "ne"
        mock_context.user_data["guidance"] = GuidanceSession(
            "owner", "wizard", step="ask_employees"
        )
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "set_hours"

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_step_add_employee(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "Marko"
        mock_context.bot_data["_sessionmaker"] = None
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_employee")
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert "Marko" in mock_context.user_data["guidance"].data["employees"]

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_step_add_employee_with_sm(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "Jovana"
        mock_session = AsyncMock()
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=mock_session)
        mock_owner = MagicMock(id=1)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_owner
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_employee")
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        mock_session.add.assert_called_once()
        mock_session.commit.assert_awaited_once()
        assert "Jovana" in mock_context.user_data["guidance"].data["employees"]

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_step_ask_locations_yes(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "da"
        mock_context.user_data["guidance"] = GuidanceSession(
            "owner", "wizard", step="ask_locations"
        )
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "add_location"

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_step_ask_locations_no(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "ne"
        mock_context.user_data["guidance"] = GuidanceSession(
            "owner", "wizard", step="ask_locations"
        )
        with patch("src.handlers.guidance_owner.end_guidance"):
            from src.handlers.guidance_owner import handle_wizard_input

            result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "done"

    async def test_wizard_unknown_step(self, mock_update, mock_context):
        mock_update.message.text = "unknown"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="nonexistent")
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is False

    @patch("src.handlers.guidance_owner.load_config")
    async def test_next_step_ask_employees_no(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_context.user_data["guidance"] = GuidanceSession(
            "owner", "wizard", step="ask_employees"
        )
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "set_hours"

    @patch("src.handlers.guidance_owner.load_config")
    async def test_next_step_ask_employees_yes_direct(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "da"
        mock_context.user_data["guidance"] = GuidanceSession(
            "owner", "wizard", step="ask_employees"
        )
        from src.handlers.guidance_owner import _wizard_next_step

        result = await _wizard_next_step(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "add_employee"
        assert mock_context.user_data["guidance"].data["employees"] == []

    @patch("src.handlers.guidance_owner.load_config")
    async def test_next_step_add_employee(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_employee")
        mock_context.user_data["guidance"].data["employees"] = ["Marko"]
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "set_hours"
        mock_update.message.reply_text.assert_awaited_once()

    @patch("src.handlers.guidance_owner.load_config")
    async def test_next_step_save_services(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_session = AsyncMock()
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=mock_session)
        mock_owner = MagicMock(id=1)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_owner
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        mock_context.user_data["guidance"].data["services"] = [
            {"name": "Šišanje", "duration": 30, "price": 800.0},
        ]
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        mock_session.add.assert_called_once()
        mock_session.commit.assert_awaited_once()
        assert mock_context.user_data["guidance"].step == "ask_employees"

    @patch("src.handlers.guidance_owner.load_config")
    async def test_next_step_save_hours(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_session = AsyncMock()
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=mock_session)
        mock_owner = MagicMock(id=1)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_owner
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="set_hours")
        mock_context.user_data["guidance"].data["hours"] = [("pon", "09:00", "17:00")]
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        mock_session.add.assert_called_once()
        mock_session.commit.assert_awaited_once()
        assert mock_context.user_data["guidance"].step == "ask_locations"

    @patch("src.handlers.guidance_owner.load_config")
    async def test_next_step_add_location(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_location")
        with patch("src.handlers.guidance_owner.end_guidance") as mock_end:
            from src.handlers.guidance_owner import handle_wizard_input

            result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert mock_context.user_data["guidance"].step == "done"
        mock_end.assert_called_once_with(mock_context)

    @patch("src.handlers.guidance_owner.load_config")
    async def test_next_step_unmatched(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "gotovo"
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="nonexistent")
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is False

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_add_location_with_sm(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.message.text = "Novi Sad"
        mock_session = AsyncMock()
        mock_session.__aenter__.return_value = mock_session
        mock_session.__aexit__.return_value = None
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=mock_session)
        mock_owner = MagicMock(id=1)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_owner
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_location")
        mock_context.user_data["guidance"].data["locations"] = []
        from src.handlers.guidance_owner import handle_wizard_input

        result = await handle_wizard_input(mock_update, mock_context)
        assert result is True
        assert "Novi Sad" in mock_context.user_data["guidance"].data["locations"]
        mock_session.add.assert_called_once()
        mock_session.commit.assert_awaited_once()

    @patch("src.handlers.guidance_owner.load_config")
    async def test_wizard_asks_for_template_first(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None

        with patch("src.handlers.guidance_owner.list_templates", return_value=["frizer", "zubar"]):
            await start_owner_wizard(mock_update, mock_context)

        text = mock_update.message.reply_text.call_args[0][0]
        assert "šablon" in text or "template" in text
        assert "frizer" in text


class TestCmdSetup:
    @patch("src.decorators.owner_check.load_config")
    @patch("src.handlers.guidance_owner.load_config")
    @patch("src.handlers.guidance_owner.list_templates", return_value=[])
    async def test_setup_starts_wizard_for_owner(
        self, mock_templates, mock_load, mock_load_decorator, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_load_decorator.return_value = mock_cfg
        mock_update.effective_user.id = mock_cfg.bot.owner_id
        await cmd_setup(mock_update, mock_context)
        assert mock_context.user_data["guidance"].active is True
        assert mock_context.user_data["guidance"].step == "add_service"

    @patch("src.decorators.owner_check.load_config")
    @patch("src.handlers.guidance_owner.load_config")
    async def test_setup_rejects_non_owner(self, mock_load, mock_load_decorator, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_load_decorator.return_value = mock_cfg
        mock_update.effective_user.id = 999
        await require_owner(cmd_setup)(mock_update, mock_context)
        assert "guidance" not in mock_context.user_data or not mock_context.user_data.get(
            "guidance"
        )

    @patch("src.decorators.owner_check.load_config")
    @patch("src.handlers.guidance_owner.load_config")
    @patch("src.handlers.guidance_owner.list_templates", return_value=[])
    async def test_setup_clears_existing_guidance(
        self, mock_templates, mock_load, mock_load_decorator, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_load_decorator.return_value = mock_cfg
        mock_context.user_data["guidance"] = GuidanceSession("owner", "wizard", step="add_service")
        mock_context.user_data["guidance"].data["services"] = [
            {"name": "Old", "duration": 30, "price": 500}
        ]
        mock_update.effective_user.id = mock_cfg.bot.owner_id
        with patch("src.handlers.guidance_owner.end_guidance") as mock_end:
            await cmd_setup(mock_update, mock_context)
        mock_end.assert_called_once_with(mock_context)
        assert mock_context.user_data["guidance"].active is True
        assert mock_context.user_data["guidance"].data.get("services") == []
