"""build_app token rezolucija — env > DB > SystemExit (F1.2; F3.5: toml
fallback UKLONJEN — WARNING grana više ne postoji).

Review focus #1: DB red ne postoji -> glasan SystemExit sa bot_id.
Review focus #2: env override (legacy `:` diskriminator) i dalje pobedjuje.
Review focus #3: InvalidTag -> SystemExit sa uputstvom rotacije (GR-9).

LEDGER (Task 1 finding): dotenv ucita repo .env za vrijeme testova ->
BOT_TOKEN bi "uvijek bio set"; autouse fixture ispod neutralise to.
"""

import logging
import os

import pytest
from cryptography.exceptions import InvalidTag

from src.config import BotConfig, Config


def _cfg(token_encrypted: str = "") -> Config:
    return Config(bot=BotConfig(token_encrypted=token_encrypted))


@pytest.fixture
def bot_master_key(monkeypatch):
    """Lokalna kopija — tests/postgres/conftest nije vidljiv iz tests/unit."""
    key = os.urandom(32).hex()
    monkeypatch.setenv("BOT_MASTER_KEY", key)
    return key


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """dotenv leak guard: env token keys kontrolise isključivo test."""
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.delenv("BOT_TOKEN_ENCRYPTED", raising=False)


def test_env_token_skips_resolver(monkeypatch):
    """(a) env BOT_TOKEN set -> resolver NE pozvan (review focus #2)."""
    import src.bot.child.main as child_main
    import src.services.token_resolver as tr

    calls = []
    monkeypatch.setattr(
        tr, "resolve_token_encrypted_sync", lambda bid: calls.append(bid)
    )
    monkeypatch.setenv("BOT_TOKEN", "123:envtok")

    cfg = _cfg("123:envtok")  # load_config env-override ispred helpera
    child_main._resolve_startup_token(cfg, "tst-bot")

    assert calls == []
    assert cfg.bot.token_encrypted == "123:envtok"


def test_db_token_used(monkeypatch, bot_master_key):
    """(b) bez env + resolver vrati ciphertext -> cfg.bot.token_encrypted == DB."""
    import src.bot.child.main as child_main
    import src.services.token_resolver as tr
    from src.security import encrypt_token

    cipher = encrypt_token("123:ABC")
    monkeypatch.setattr(tr, "resolve_token_encrypted_sync", lambda bid: cipher)

    cfg = _cfg("")
    child_main._resolve_startup_token(cfg, "tst-frizer")

    assert cfg.bot.token_encrypted == cipher


def test_no_toml_fallback_system_exit(monkeypatch, caplog, bot_master_key):
    """(c→F3.5) resolver None + cfg ima 'token' -> SystemExit (toml fallback
    je UKLONJEN; nema više WARNING 'F3' grane — replaced per brief)."""
    import src.bot.child.main as child_main
    import src.services.token_resolver as tr
    from src.security import encrypt_token

    cipher = encrypt_token("123:toml")
    monkeypatch.setattr(tr, "resolve_token_encrypted_sync", lambda bid: None)
    caplog.set_level(logging.WARNING)

    cfg = _cfg(cipher)
    with pytest.raises(SystemExit) as ei:
        child_main._resolve_startup_token(cfg, "tst-frizer")

    assert "tst-frizer" in str(ei.value)
    assert not any(
        r.levelno >= logging.WARNING and "F3" in r.getMessage()
        for r in caplog.records
    ), "WARNING toml-fallback grane ne sme postojati (F3.5)"


def test_no_token_exits(monkeypatch):
    """(d) resolver None + cfg prazan -> SystemExit sa bot_id (review focus #1)."""
    import src.bot.child.main as child_main
    import src.services.token_resolver as tr

    monkeypatch.setattr(tr, "resolve_token_encrypted_sync", lambda bid: None)

    cfg = _cfg("")
    with pytest.raises(SystemExit) as ei:
        child_main._resolve_startup_token(cfg, "tst-frizer")

    assert "tst-frizer" in str(ei.value)


def test_invalid_tag_rotation_hint(monkeypatch):
    """(e) InvalidTag pri eager decrypt -> SystemExit sa 'rotacij' (review focus #3)."""
    import src.bot.child.main as child_main
    import src.security
    import src.services.token_resolver as tr

    def _raise(value):
        raise InvalidTag

    monkeypatch.setattr(src.security, "decrypt_token", _raise)
    # resolver mockovan: unit test NE smije dirati pravu DB; F3.5: "loš
    # šifrat" dolazi iz DB (env/toml fallback putanja više ne postoji)
    monkeypatch.setattr(
        tr, "resolve_token_encrypted_sync", lambda bid: "stari-sifrat-bez-dvotacke"
    )

    cfg = _cfg("")
    with pytest.raises(SystemExit) as ei:
        child_main._resolve_startup_token(cfg, "tst-frizer")

    assert "rotacij" in str(ei.value).lower()
