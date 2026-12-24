from __future__ import annotations

import os
from pathlib import Path

import pytest
import toml

from src.config import BotConfig, load_config


@pytest.fixture
def sample_toml(tmp_path: Path) -> Path:
    cfg = {
        "bot": {
            "token": "plain_token_123",
            "owner_id": 12345,
            "template": "frizer",
            "timezone": "Europe/Belgrade",
            "language": "sr",
        },
        "log_level": "DEBUG",
    }
    path = tmp_path / "test_bot.toml"
    with open(path, "w") as f:
        toml.dump(cfg, f)
    return path


class TestBotConfig:
    def test_minimal_config(self):
        cfg = BotConfig(token_encrypted="ab12", owner_id=1)
        assert cfg.owner_id == 1
        assert cfg.timezone == "Europe/Belgrade"
        assert cfg.language == "sr"
        assert cfg.booking_type == "fixed"

    def test_token_property_requires_env(self):
        os.environ.pop("BOT_MASTER_KEY", None)
        cfg = BotConfig(token_encrypted="ab12", owner_id=1)
        with pytest.raises(RuntimeError, match="BOT_MASTER_KEY"):
            _ = cfg.token

    def test_custom_values(self):
        cfg = BotConfig(
            token_encrypted="ab12",
            owner_id=2,
            template="frizer",
            location="Novi Sad",
            buffer_minutes=15,
        )
        assert cfg.template == "frizer"
        assert cfg.location == "Novi Sad"
        assert cfg.buffer_minutes == 15


class TestLoadConfig:
    def test_loads_valid_config(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {
                "token": "enc_abc123",
                "owner_id": 42,
                "template": "frizer",
            },
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        # F3.5: bot put ne čita više toml — toml parsing pokriven infra putem
        result = load_config("config")
        assert result.bot.owner_id == 42
        assert result.bot.template == "frizer"
        assert result.log_level == "INFO"

    def test_uses_env_token_over_file(self, monkeypatch, tmp_path):
        """F3.5/GR-11: env priority ostaje na infra putu.

        dotenv BOT_TOKEN neutralisan — pre-existing dug (Task 7 finding:
        load_dotenv() na importu src.config uvlači repo .env BOT_TOKEN koji
        na load_config:188 pobedi BOT_TOKEN_ENCRYPTED).
        """
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("BOT_TOKEN", raising=False)  # dotenv leak guard
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {
                "token": "file_token",
                "owner_id": 1,
            },
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        monkeypatch.setenv("BOT_TOKEN_ENCRYPTED", "env_token")
        result = load_config("config")
        assert result.bot.token_encrypted == "env_token"

    def test_bot_path_no_toml_fallback(self, monkeypatch, tmp_path):
        """F3.5: bot put NE pada na config.toml — cache miss →
        FileNotFoundError 'DB assembly nije pokrenut' (čak i kad config.toml
        postoji; toml fallback je uklonjen)."""
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {
                "token": "fallback_token",
                "owner_id": 99,
            },
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        with pytest.raises(FileNotFoundError, match="DB assembly"):
            load_config("nonexistent")

    def test_raises_if_no_config_found(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()

        with pytest.raises(FileNotFoundError, match="nonexistent"):
            load_config("nonexistent")

    def test_godfather_env_token_over_file(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {"token": "enc_abc123", "owner_id": 1},
            "godfather": {"token_encrypted": "file_gf_token", "owner_telegram_id": 7},
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        monkeypatch.setenv("GODFATHER_BOT_TOKEN", "env_gf_token")
        result = load_config("config")
        assert result.godfather.token_encrypted == "env_gf_token"
        assert result.godfather.owner_telegram_id == 7

    def test_godfather_token_from_toml_when_no_env(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("GODFATHER_BOT_TOKEN", raising=False)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {"token": "enc_abc123", "owner_id": 1},
            "godfather": {"token_encrypted": "file_gf_token", "owner_telegram_id": 7},
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        result = load_config("config")
        assert result.godfather.token_encrypted == "file_gf_token"

    def test_godfather_token_defaults_empty(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        monkeypatch.delenv("GODFATHER_BOT_TOKEN", raising=False)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {"bot": {"token": "enc_abc123", "owner_id": 1}}
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        result = load_config("config")
        assert result.godfather.token_encrypted == ""

    def test_loads_services_from_config(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {
                "token": "tok",
                "owner_id": 1,
                "services": [
                    {"name": "Šišanje", "duration_minutes": 30, "price": 15.0},
                    {"name": "Brada", "duration_minutes": 15, "price": 10.0},
                ],
            },
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        # F3.5: toml parsing infra putem (bot services = DB, vidi test_db_source)
        result = load_config("config")
        assert len(result.bot.services) == 2
        assert result.bot.services[0].name == "Šišanje"
        assert result.bot.services[0].duration_minutes == 30
        assert result.bot.services[1].price == 10.0

    def test_loads_schedule_from_config(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {
                "token": "tok",
                "owner_id": 1,
                "schedule": [
                    {"day_of_week": 1, "start_time": "09:00", "end_time": "17:00"},
                    {"day_of_week": 3, "start_time": "10:00", "end_time": "18:00"},
                ],
            },
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        # F3.5: toml parsing infra putem (bot schedule = DB, vidi test_db_source)
        result = load_config("config")
        assert len(result.bot.schedule) == 2
        assert result.bot.schedule[0].day_of_week == 1
        assert result.bot.schedule[0].start_time == "09:00"

    def test_services_default_empty_list(self):
        cfg = BotConfig(token_encrypted="tok", owner_id=1)
        assert cfg.services == []
        assert cfg.schedule == []

    def test_schedule_item_time_strings(self):
        from src.config import ScheduleItem

        item = ScheduleItem(day_of_week=1, start_time="09:00", end_time="17:00")
        assert item.start_time == "09:00"
        assert item.end_time == "17:00"


class TestGodfatherConfig:
    def test_godfather_api_key_from_env(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {"token": "tok", "owner_id": 1},
            "godfather": {"api_url": "http://127.0.0.1:9000"},
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        monkeypatch.setenv("BOT_MASTER_KEY", "secret-key")
        # F3.5: godfather sekcija kroz infra put (bot path = DB keš only)
        result = load_config("config")

        assert result.godfather.api_url == "http://127.0.0.1:9000"
        assert result.godfather.api_key == "secret-key"

    def test_godfather_api_key_defaults_from_config(self, monkeypatch, tmp_path):
        monkeypatch.chdir(tmp_path)
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        cfg_data = {
            "bot": {"token": "tok", "owner_id": 1},
            "godfather": {"api_key": "file-key"},
        }
        cfg_path = config_dir / "config.toml"
        with open(cfg_path, "w") as f:
            toml.dump(cfg_data, f)

        monkeypatch.delenv("BOT_MASTER_KEY", raising=False)
        # F3.5: godfather sekcija kroz infra put (bot path = DB keš only)
        result = load_config("config")

        assert result.godfather.api_key == "file-key"
        assert result.godfather.api_url == "http://127.0.0.1:8002"


@pytest.mark.skipif(
    not Path("config/frizer-e276ed25.toml").exists(),
    reason="local deploy config not present",
)
def test_frizer_config_booking_horizon_is_30_days():
    cfg = load_config("frizer-e276ed25")
    assert cfg.bot.booking_horizon_days == 30
