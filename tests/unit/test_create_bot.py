from __future__ import annotations

import os
from pathlib import Path

import pytest
import toml

from scripts.create_bot import create_config, generate_bot_id, main, parse_args
from src.security import decrypt_token


def _set_key() -> None:
    os.environ["BOT_MASTER_KEY"] = "aa" * 32


class TestGenerateBotId:
    def test_includes_template_prefix(self):
        bot_id = generate_bot_id("frizer")
        assert bot_id.startswith("frizer-")

    def test_includes_random_hex(self):
        ids = {generate_bot_id("test") for _ in range(100)}
        assert len(ids) == 100


class TestCreateConfig:
    def test_creates_toml_file(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        path = create_config(
            bot_id="test-bot-1",
            token="secret123",
            owner_id=42,
            template="frizer",
            config_dir=config_dir,
        )
        assert path.exists()
        assert path.name == "test-bot-1.toml"

    def test_encrypts_token_in_file(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        create_config(
            bot_id="bot1",
            token="my_token_abc",
            owner_id=1,
            template="frizer",
            config_dir=config_dir,
        )
        raw = toml.load(config_dir / "bot1.toml")
        stored = raw["bot"]["token_encrypted"]
        assert stored != "my_token_abc"
        assert decrypt_token(stored) == "my_token_abc"

    def test_stores_owner_id(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        create_config(
            bot_id="bot2",
            token="tok",
            owner_id=999,
            template="frizer",
            config_dir=config_dir,
        )
        raw = toml.load(config_dir / "bot2.toml")
        assert raw["bot"]["owner_id"] == 999

    def test_creates_config_dir_if_missing(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "nonexistent" / "config"
        create_config(
            bot_id="bot3",
            token="tok",
            owner_id=1,
            template="frizer",
            config_dir=config_dir,
        )
        assert config_dir.exists()

    def test_includes_template_structure(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        create_config(
            bot_id="bot4",
            token="tok",
            owner_id=1,
            template="frizer",
            config_dir=config_dir,
        )
        raw = toml.load(config_dir / "bot4.toml")
        assert len(raw["bot"]["services"]) >= 3
        assert len(raw["bot"]["schedule"]) >= 3

    def test_includes_template_settings(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        create_config(
            bot_id="bot5",
            token="tok",
            owner_id=1,
            template="tetovaza",
            config_dir=config_dir,
        )
        raw = toml.load(config_dir / "bot5.toml")
        assert raw["bot"]["cancel_deadline_min"] == 480
        assert raw["bot"]["timezone"] == "Europe/Belgrade"
        assert raw["bot"]["template"] == "tetovaza"

    def test_keeps_owner_and_token_after_merge(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        create_config(
            bot_id="bot6",
            token="tok",
            owner_id=7,
            template="frizer",
            config_dir=config_dir,
        )
        raw = toml.load(config_dir / "bot6.toml")
        assert raw["bot"]["owner_id"] == 7
        assert raw["bot"]["token_encrypted"] != "tok"

    def test_invalid_template_raises(self, tmp_path: Path):
        _set_key()
        config_dir = tmp_path / "config"
        with pytest.raises(FileNotFoundError):
            create_config(
                bot_id="bot7",
                token="tok",
                owner_id=1,
                template="nepostojeci",
                config_dir=config_dir,
            )


class TestParseArgs:
    def test_requires_template(self):
        with pytest.raises(SystemExit):
            parse_args(["--owner-id", "123"])

    def test_requires_owner_id(self):
        with pytest.raises(SystemExit):
            parse_args(["--template", "frizer"])

    def test_parses_all_args(self):
        args = parse_args(
            [
                "--template",
                "frizer",
                "--owner-id",
                "42",
                "--token",
                "abc:def",
                "--bot-id",
                "my-bot",
                "--start",
            ]
        )
        assert args.template == "frizer"
        assert args.owner_id == 42
        assert args.token == "abc:def"
        assert args.bot_id == "my-bot"
        assert args.start is True


class TestMain:
    def test_fails_without_token(self):
        os.environ.pop("BOT_MASTER_KEY", None)
        rc = main(["--template", "frizer", "--owner-id", "1"])
        assert rc == 1

    def test_creates_config_and_returns_zero(self, tmp_path: Path, monkeypatch):
        _set_key()
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("BOT_TOKEN", "env_token_123")
        rc = main(["--template", "frizer", "--owner-id", "42"])
        assert rc == 0
        config_files = list(Path("config").glob("*.toml"))
        assert len(config_files) == 1
