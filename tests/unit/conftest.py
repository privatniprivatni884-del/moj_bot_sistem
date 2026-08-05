from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_network_currency(monkeypatch):
    async def _no_rate(*args, **kwargs):
        return None

    from src.services import currency as currency_mod

    monkeypatch.setattr(currency_mod, "_fetch_live_rate", _no_rate)
    currency_mod._RATE_CACHE.clear()
    yield
    currency_mod._RATE_CACHE.clear()
