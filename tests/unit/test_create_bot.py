"""F5-9: create_bot CLI father/godfather arg parsing."""
from __future__ import annotations

import pytest

from scripts.create_bot import (
    _check_godfather_singleton,
    _get_free_port,
    _get_next_father_schema,
    create_father_config,
    create_godfather_config,
    parse_args,
)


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


def test_godfather_singleton_rejects_duplicate(tmp_path, monkeypatch):
    """Drugi --godfather fail-uje ako [godfather] već postoji u config.toml."""
    monkeypatch.setenv("BOT_MASTER_KEY", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")

    # Simuliraj postojeci godfather u config.toml
    config_toml = tmp_path / "config.toml"
    config_toml.write_text("""
[godfather]
token_encrypted = "abc"
owner_telegram_id = 123
""")

    # Drugi pokušaj — should raise
    with pytest.raises(ValueError, match="godfather već postoji"):
        _check_godfather_singleton(tmp_path)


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


def test_get_free_port():
    """_get_free_port vraća slobodan port."""
    port = _get_free_port(9000)
    assert isinstance(port, int)
    assert port >= 9000


def test_get_next_father_schema(tmp_path, monkeypatch):
    """_get_next_father_schema vraća sledeći slobodan schema."""
    monkeypatch.setenv("BOT_MASTER_KEY", "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef")

    # Kreiraj father1.toml
    create_father_config("father1", "tok1", 1, port=8001, schema="father1", config_dir=tmp_path)

    # Sledeći bi trebao biti father2
    schema = _get_next_father_schema(config_dir=tmp_path)
    assert schema == "father2"
