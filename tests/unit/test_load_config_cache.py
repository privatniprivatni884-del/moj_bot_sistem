"""load_config bot cache (F2.3): hit bez file I/O; miss → toml + WARNING.

Brief Task 9: cache API (set/get/invalidate/refresh) + ponašanje bot puta.
Infra "config" put i env override-ovi NETAKNUTI (GR-4). Ruling: miss NE
puni keš — keš je DB-izvor; toml fallback ostaje vidljiv (WARNING po pozivu
dok refresh ne odradi, task 10) i ne curi između testova (test_config.py
koristi isti bot_id s različitim tmp sadržajem).
"""

import logging

import pytest
import toml

import src.config as config_mod
from src.config import (
    BotConfig,
    Config,
    get_bot_config_cache,
    invalidate_bot_config_cache,
    load_config,
    refresh_bot_config_cache,
    set_bot_config_cache,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    config_mod._BOT_CONFIG_CACHE.clear()
    yield
    config_mod._BOT_CONFIG_CACHE.clear()


def _write_bot_toml(tmp_path, bot_id="cachedbot", **bot_fields):
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(exist_ok=True)
    data = {"bot": {"owner_id": 7, **bot_fields}}
    with open(cfg_dir / f"{bot_id}.toml", "w") as f:
        toml.dump(data, f)
    return tmp_path


def test_hit_returns_cached_without_file_io(tmp_path, monkeypatch):
    """(a) cache hit → toml.load NE poziva se (nema file I/O na hit putu)."""
    monkeypatch.chdir(tmp_path)  # config dir NE postoji — hit mora proći bez njega
    cached = Config(bot=BotConfig(owner_id=999))
    set_bot_config_cache("cachedbot", cached)

    def _boom(*args, **kwargs):
        raise AssertionError("toml.load pozvan na cache hit putu")

    monkeypatch.setattr(toml, "load", _boom)
    result = load_config("cachedbot")
    assert result is cached


def test_miss_with_toml_logs_warning_and_does_not_cache(
    tmp_path, monkeypatch, caplog
):
    """(b) miss + toml → WARNING 'DB cache prazan — toml fallback (F2 ciklus)'.

    Ruling: miss NE puni keš (keš = DB-izvor; toml fallback ostaje vidljiv).
    """
    monkeypatch.chdir(tmp_path)
    _write_bot_toml(tmp_path, timezone="Europe/Belgrade")
    caplog.set_level(logging.WARNING, logger="src.config")

    result = load_config("cachedbot")

    assert result.bot.owner_id == 7
    assert result.bot.timezone == "Europe/Belgrade"
    assert any(
        "DB cache prazan" in r.message and "toml fallback" in r.message
        for r in caplog.records
    ), f"WARNING nedostaje: {[r.message for r in caplog.records]}"
    assert get_bot_config_cache("cachedbot") is None, "miss ne sme puniti keš"


def test_miss_without_toml_raises_filenotfound(tmp_path, monkeypatch):
    """(c) miss + nema toml-a → FileNotFoundError (postojeće ponašanje)."""
    monkeypatch.chdir(tmp_path)
    with pytest.raises(FileNotFoundError):
        load_config("cachedbot")


def test_invalidate_causes_miss_next(tmp_path, monkeypatch, caplog):
    """(d) invalidate → sledeći poziv je miss (+zasebni WARNING)."""
    monkeypatch.chdir(tmp_path)
    _write_bot_toml(tmp_path)
    set_bot_config_cache("cachedbot", Config(bot=BotConfig(owner_id=1)))
    assert get_bot_config_cache("cachedbot") is not None

    invalidate_bot_config_cache("cachedbot")
    assert get_bot_config_cache("cachedbot") is None

    caplog.set_level(logging.WARNING, logger="src.config")
    load_config("cachedbot")
    assert any("DB cache prazan" in r.message for r in caplog.records)


def test_infra_config_path_never_cached(tmp_path, monkeypatch):
    """GR-4: infra "config" put — keš se NE dira, toml se uvek čita."""
    monkeypatch.chdir(tmp_path)
    _write_bot_toml(tmp_path, bot_id="config", owner_id=42)
    set_bot_config_cache("config", Config(bot=BotConfig(owner_id=1)))

    result = load_config("config")

    assert result.bot.owner_id == 42  # toml, ne keš


async def test_refresh_sets_cache_from_assembly(monkeypatch):
    """refresh_bot_config_cache: assemble → set keš; vraća Config."""
    import src.config.db_source as db_source

    fake = Config(bot=BotConfig(owner_id=5))

    async def _fake_assemble(bot_id, db_cfg):
        return fake

    monkeypatch.setattr(db_source, "assemble_bot_config", _fake_assemble)
    result = await refresh_bot_config_cache("somebot", None)

    assert result is fake
    assert get_bot_config_cache("somebot") is fake


async def test_refresh_none_does_not_set_cache(monkeypatch):
    """assemble → None (nema redova) → keš ostaje prazan, refresh vraća None."""
    import src.config.db_source as db_source

    async def _fake_assemble(bot_id, db_cfg):
        return None

    monkeypatch.setattr(db_source, "assemble_bot_config", _fake_assemble)
    result = await refresh_bot_config_cache("somebot", None)

    assert result is None
    assert get_bot_config_cache("somebot") is None
