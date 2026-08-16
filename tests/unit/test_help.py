from __future__ import annotations

from unittest.mock import MagicMock

from src.services.help import help_suffix, is_help_enabled


def _ctx(help_enabled=None):
    ctx = MagicMock()
    ud = {}
    if help_enabled is not None:
        ud["help_enabled"] = help_enabled
    ctx.user_data = ud
    return ctx


def test_is_help_enabled_default_true():
    ctx = MagicMock()
    ctx.user_data = {}
    assert is_help_enabled(ctx) is True


def test_is_help_enabled_false_when_set():
    assert is_help_enabled(_ctx(help_enabled=False)) is False


def test_is_help_enabled_true_when_set():
    assert is_help_enabled(_ctx(help_enabled=True)) is True


def test_is_help_enabled_none_user_data():
    ctx = MagicMock()
    ctx.user_data = None
    assert is_help_enabled(ctx) is True


def test_help_suffix_adds_when_on():
    assert help_suffix(_ctx(help_enabled=True), "Greska", "Koristi HH:MM") == (
        "Greska\nKoristi HH:MM"
    )


def test_help_suffix_omits_when_off():
    assert help_suffix(_ctx(help_enabled=False), "Greska", "Koristi HH:MM") == "Greska"
