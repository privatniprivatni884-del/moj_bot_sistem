from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def e2e_bot_id_env(monkeypatch):
    """E2E smoke test mora da koristi BOT_ID iz env, ne hardkodovani.

    Ako BOT_ID nije postavljen, test se preskače (nema body-ja za taj bot).
    Default pratimo spec: nema hardkodovanog bot_id.
    """
    if not os.environ.get("BOT_ID"):
        pytest.skip("BOT_ID env nije postavljen — e2e se preskače (lokalno: BOT_ID=<bot_id>)")
