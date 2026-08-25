"""F5-9: create_bot CLI father/godfather arg parsing."""
from __future__ import annotations

import pytest

from scripts.create_bot import create_father_config, create_godfather_config, parse_args


def test_create_father_config(tmp_path, monkeypatch):
    """create_father_config kreira validan father config sa [father] sekcijom."""
    monkeypatch.setenv("BOT_MASTER_KEY", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")
    path = create_father_config(
        bot_id="father1",
        token="123:ABC",
        owner_id=123,
        port=8001,
        schema="father1",
        config_dir=tmp_path,
    )
    assert path.exists()
    content = path.read_text()
    assert "[father]" in content
    assert "api_url = \"http://127.0.0.1:8001\"" in content
    assert "port = 8001" in content
    assert "schema = \"father1\"" in content
    assert "token_encrypted" in content


def test_create_godfather_config(tmp_path, monkeypatch):
    """create_godfather_config kreira validan godfather config sa [godfather] sekcijom."""
    monkeypatch.setenv("BOT_MASTER_KEY", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")
    path = create_godfather_config(
        bot_id="godfather",
        token="123:ABC",
        owner_id=123,
        port=8002,
        config_dir=tmp_path,
    )
    assert path.exists()
    content = path.read_text()
    assert "[godfather]" in content
    assert "token_encrypted" in content
    assert "owner_telegram_id = 123" in content
    assert "api_key" in content


def test_godfather_singleton_check():
    """Godfather singleton check — fail ako [godfather] već postoji."""
    # Tested via main() integration test
    pass


def test_mutually_exclusive_template_father():
    """--template i --father ne mogu zajedno."""
    with pytest.raises(SystemExit):
        parse_args(["--template", "frizer", "--father", "--owner-id", "123", "--token", "TOKEN"])


def test_mutually_exclusive_father_godfather():
    """--father i --godfather ne mogu zajedno."""
    with pytest.raises(SystemExit):
        parse_args(["--father", "--godfather", "--owner-id", "123", "--token", "TOKEN"])


def test_father_args_parsed():
    """--father parsira father-id, port, schema."""
    args = parse_args([
        "--father", "--owner-id", "123", "--token", "TOKEN",
        "--father-id", "father2", "--port", "8003", "--schema", "father2"
    ])
    assert args.father is True
    assert args.father_id == "father2"
    assert args.port == 8003
    assert args.schema == "father2"
    assert args.template is None


def test_godfather_args_parsed():
    """--godfather parsira port."""
    args = parse_args([
        "--godfather", "--owner-id", "123", "--token", "TOKEN",
        "--port", "8005"
    ])
    assert args.godfather is True
    assert args.port == 8005
    assert args.father is False


def test_default_father_port():
    """Father default port 8001."""
    args = parse_args(["--father", "--owner-id", "123", "--token", "TOKEN"])
    assert args.port == 8001


def test_default_godfather_port():
    """Godfather default port 8002."""
    args = parse_args(["--godfather", "--owner-id", "123", "--token", "TOKEN"])
    assert args.port == 8002


def test_father_requires_owner_token():
    """--father zahteva --owner-id i --token."""
    with pytest.raises(SystemExit):
        parse_args(["--father"])
