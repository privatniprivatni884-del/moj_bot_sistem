"""F6-8: father_api_url parametar — URL se prosleđuje, ne hardkodira."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from src.config import DEFAULT_FATHER_API_URL, Config


def test_default_constant_moved_to_config():
    assert DEFAULT_FATHER_API_URL == "http://127.0.0.1:8001"


def test_config_has_father_section_default():
    cfg_dict = {
        "bot": {"token_encrypted": "x", "owner_id": 1},
    }
    cfg = Config(**cfg_dict)
    assert cfg.father.api_url == DEFAULT_FATHER_API_URL


def test_config_father_section_override():
    cfg = Config(**{
        "bot": {"token_encrypted": "x", "owner_id": 1},
        "father": {"api_url": "http://127.0.0.1:9999"},
    })
    assert cfg.father.api_url == "http://127.0.0.1:9999"


@pytest.mark.asyncio
async def test_register_with_father_custom_url():
    posted_urls = []

    class FakeResp:
        status = 200

        async def json(self):
            return {"status": "registered"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

    class FakePostCtx:
        def __init__(self, url, **kw):
            posted_urls.append(url)

        async def __aenter__(self):
            return FakeResp()

        async def __aexit__(self, *a):
            return None

    class FakeSession:
        def post(self, url, **kw):
            return FakePostCtx(url, **kw)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

    from src.services import registry_client

    bot_cfg = type("B", (), {"token_encrypted": "tok", "owner_id": 5})()
    db_cfg = type("D", (), {})()
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "k"}),
        patch.object(registry_client.aiohttp, "ClientSession", return_value=FakeSession()),
    ):
        ok = await registry_client.register_with_father(
            "b1", bot_cfg, db_cfg, father_api_url="http://127.0.0.1:8765"
        )
    assert ok is True
    assert posted_urls == ["http://127.0.0.1:8765/api/register"]


def test_load_config_reads_father_section(tmp_path, monkeypatch):
    import toml

    conf_dir = tmp_path / "config"
    conf_dir.mkdir()
    with open(conf_dir / "b1.toml", "w") as f:
        toml.dump(
            {
                "bot": {"token_encrypted": "enc", "owner_id": 7},
                "father": {"api_url": "http://127.0.0.1:9001"},
            },
            f,
        )
    monkeypatch.chdir(tmp_path)

    from src.config import load_config

    cfg = load_config("b1")
    assert cfg.father.api_url == "http://127.0.0.1:9001"
