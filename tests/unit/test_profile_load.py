from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CommandHandler

from src.decorators.owner_check import require_owner
from src.handlers.profile_load import _config_path, cmd_profile_load, profile_load_handler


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
    ctx.args = ["frizer"]
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    return ctx


@pytest.fixture(autouse=True)
def _owner_gate_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    with patch("src.decorators.owner_check.load_config", return_value=cfg):
        yield


def _make_template() -> dict:
    return {
        "bot": {
            "template": "frizer",
            "timezone": "Europe/Belgrade",
            "cancel_deadline_min": 120,
            "services": [{"name": "Brada", "duration_minutes": 15, "price": 10.0}],
            "schedule": [
                {"day_of_week": 2, "start_time": "09:00", "end_time": "17:00"}
            ],
        }
    }


def _make_owner():
    owner = MagicMock()
    owner.id = 1
    owner.telegram_id = 8855637769
    return owner


def _mock_sm_with_owner() -> MagicMock:
    result = MagicMock()
    result.scalar_one_or_none.return_value = _make_owner()
    session = AsyncMock()
    session.execute = AsyncMock(return_value=result)
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock()
    sm.return_value = cm
    return sm


class TestCmdProfileLoad:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_profile_load)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.profile_load.list_templates", return_value=["frizer", "zubar"])
    @patch("src.handlers.profile_load.load_config")
    async def test_no_args_lists_profiles(self, mock_cfg, mock_list, mock_update, mock_context):
        mock_cfg.return_value.bot.owner_id = 8855637769
        mock_context.args = []
        await cmd_profile_load(mock_update, mock_context)
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Dostupni profili: frizer, zubar" in text

    @patch("src.handlers.profile_load.list_templates", return_value=["frizer"])
    @patch("src.handlers.profile_load.load_template", side_effect=FileNotFoundError)
    @patch("src.handlers.profile_load.load_config")
    async def test_unknown_template(self, mock_cfg, mock_load, mock_list, mock_update, mock_context):
        mock_cfg.return_value.bot.owner_id = 8855637769
        await cmd_profile_load(mock_update, mock_context)
        text = mock_update.message.reply_text.call_args[0][0]
        assert "ne postoji" in text

    @patch("src.handlers.profile_load.load_template")
    @patch("src.handlers.profile_load.load_config")
    async def test_no_db_shows_error(self, mock_cfg, mock_load, mock_update, mock_context):
        mock_cfg.return_value.bot.owner_id = 8855637769
        mock_load.return_value = _make_template()
        await cmd_profile_load(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.profile_load.sync_config_to_db")
    @patch("src.handlers.profile_load.load_config")
    @patch("src.handlers.profile_load.atomic_toml_write")
    @patch("src.handlers.profile_load.load_template")
    @patch("src.handlers.profile_load._config_path")
    async def test_success_path(
        self,
        mock_path,
        mock_load,
        mock_write,
        mock_cfg,
        mock_sync,
        mock_update,
        mock_context,
        tmp_path: Path,
    ):
        mock_load.return_value = _make_template()
        cfg_path = tmp_path / "config.toml"
        cfg_path.write_text("[bot]\ntemplate = 'test_bot'\nservices = []\nschedule = []\n")
        mock_path.return_value = cfg_path

        cfg = MagicMock()
        cfg.bot.owner_id = 8855637769
        cfg.bot.services = [
            MagicMock(name="Šišanje"),
            MagicMock(name="Brada"),
        ]
        cfg.bot.schedule = [MagicMock(), MagicMock()]
        cfg.bot.locations = {}
        mock_cfg.return_value = cfg

        mock_context.bot_data["_sessionmaker"] = _mock_sm_with_owner()

        await cmd_profile_load(mock_update, mock_context)

        text = mock_update.message.reply_text.call_args[0][0]
        assert "✅ Profil 'frizer' učitan." in text
        assert "Dodato usluga: 2" in text
        assert "Dodato raspored dana: 2" in text
        mock_sync.assert_awaited_once()
        mock_write.assert_called_once()

    @patch("src.handlers.profile_load.load_template")
    @patch("src.handlers.profile_load._config_path")
    async def test_owner_not_found(
        self, mock_path, mock_load, mock_update, mock_context, tmp_path: Path
    ):
        mock_load.return_value = _make_template()
        cfg_path = tmp_path / "config.toml"
        cfg_path.write_text("[bot]\ntemplate = 'test_bot'\n")
        mock_path.return_value = cfg_path

        cfg = MagicMock()
        cfg.bot.owner_id = 8855637769
        cfg.bot.services = []
        cfg.bot.schedule = []
        cfg.bot.locations = {}
        with patch("src.handlers.profile_load.load_config", return_value=cfg):
            result = MagicMock()
            result.scalar_one_or_none.return_value = None
            session = AsyncMock()
            session.execute = AsyncMock(return_value=result)
            cm = AsyncMock()
            cm.__aenter__.return_value = session
            sm = MagicMock()
            sm.return_value = cm
            mock_context.bot_data["_sessionmaker"] = sm
            await cmd_profile_load(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: vlasnik nije pronađen."
        )


    @patch("src.handlers.profile_load.load_template")
    @patch("src.handlers.profile_load.load_config")
    async def test_config_read_error_replies_to_user(
        self, mock_cfg, mock_load, mock_update, mock_context
    ):
        mock_cfg.return_value.bot.owner_id = 8855637769
        mock_load.return_value = _make_template()
        mock_context.bot_data["_sessionmaker"] = _mock_sm_with_owner()
        with patch(
            "src.handlers.profile_load.toml.load",
            side_effect=Exception("corrupt toml"),
        ), patch(
            "src.handlers.profile_load._config_path",
            return_value=Path("config/missing.toml"),
        ):
            await cmd_profile_load(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: ne mogu da pročitam konfiguraciju."
        )

    @patch("src.handlers.profile_load.load_template")
    @patch("src.handlers.profile_load.load_config")
    async def test_config_without_bot_section_replies_error(
        self, mock_cfg, mock_load, mock_update, mock_context
    ):
        mock_cfg.return_value.bot.owner_id = 8855637769
        mock_load.return_value = _make_template()
        mock_context.bot_data["_sessionmaker"] = _mock_sm_with_owner()
        with patch(
            "src.handlers.profile_load.toml.load",
            return_value={"other": 1},
        ), patch(
            "src.handlers.profile_load._config_path",
            return_value=Path("config/some.toml"),
        ):
            await cmd_profile_load(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: neispravan config."
        )


class TestConfigPath:
    def test_config_path_falls_back_to_default_when_missing(
        self, tmp_path: Path, monkeypatch
    ):
        (tmp_path / "config").mkdir()
        (tmp_path / "config" / "config.toml").write_text("")
        monkeypatch.chdir(tmp_path)
        assert _config_path("nepostojeci-bot") == Path("config/config.toml")

    def test_config_path_uses_bot_specific_file_when_present(
        self, tmp_path: Path, monkeypatch
    ):
        (tmp_path / "config").mkdir()
        (tmp_path / "config" / "test_bot.toml").write_text("")
        monkeypatch.chdir(tmp_path)
        assert _config_path("test_bot") == Path("config/test_bot.toml")


def test_handler_type():
    assert isinstance(profile_load_handler, CommandHandler)
    assert profile_load_handler.commands == {"profil"}
