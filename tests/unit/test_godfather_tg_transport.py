"""Godfather TG transport (inkident 25.12 #2).

Root cause: `_telegram_bot_task` je gradio TG application sa DEFAULT httpx
transportom → `TimedOut` ka api.telegram.org (mašina bez funkcionalnog
IPv6; poznata "blokade" — child build_app već rešava IPv4 override-om).
Posledica: polling error + retry na 10s u beskonačnost, TG bot ne odgovara.

Kućni pattern: `HTTPXRequest(httpx_kwargs={"transport":
AsyncHTTPTransport(local_address="0.0.0.0")})`, gated sa `TELEGRAM_FORCE_IPV4`
(isti ugovor kao child main.py `_force_ipv4_enabled`).
"""

import pytest


def test_tg_request_obj_defaults_to_ipv4(monkeypatch):
    """Bez env varijable → IPv4 HTTPXRequest (default = uključen)."""
    monkeypatch.delenv("TELEGRAM_FORCE_IPV4", raising=False)
    from telegram.request import HTTPXRequest

    from src.bot.godfather import _tg_request_obj

    req = _tg_request_obj()
    assert isinstance(req, HTTPXRequest), (
        "godfather TG transport MORA biti IPv4 override (inkident 25.12 TimedOut)"
    )


def test_tg_request_obj_disabled_by_env(monkeypatch):
    """TELEGRAM_FORCE_IPV4=false/0/no/off → None (default transport)."""
    from src.bot.godfather import _tg_request_obj

    for val in ("false", "0", "no", "off"):
        monkeypatch.setenv("TELEGRAM_FORCE_IPV4", val)
        assert _tg_request_obj() is None, f"TELEGRAM_FORCE_IPV4={val} mora isključiti override"


@pytest.mark.parametrize("val", ("true", "1", "yes", "", "nešto"))
def test_tg_request_obj_enabled_variants(monkeypatch, val):
    """Sve druge vrednosti (uključujući prazan string) → override UKLJUČEN."""
    from telegram.request import HTTPXRequest

    from src.bot.godfather import _tg_request_obj

    monkeypatch.setenv("TELEGRAM_FORCE_IPV4", val)
    assert isinstance(_tg_request_obj(), HTTPXRequest)
