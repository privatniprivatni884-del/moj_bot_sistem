from __future__ import annotations

from unittest.mock import MagicMock, patch

from src.bot.child.main import build_app


def _mock_cfg() -> MagicMock:
    cfg = MagicMock()
    cfg.bot.token = "fake:token"
    cfg.bot.owner_id = 123
    cfg.bot.services = []
    cfg.bot.schedule = []
    cfg.bot.locations = {}
    cfg.database = MagicMock()
    return cfg


def _handler_names(app) -> set[str]:
    names: set[str] = set()
    for h in app.handlers[0]:
        if hasattr(h, "commands"):
            names.update(h.commands)
    return names


def test_child_registers_commands_from_registry():
    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        app = build_app("test")
    names = _handler_names(app)
    assert "dodaj_uslugu" in names
    assert "pomoc" in names and "help" in names
    assert "otkazi" in names and "cancel" in names


def test_child_registers_calv_appt_handler_before_generic_calv():
    from telegram.ext import CallbackQueryHandler

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        app = build_app("test")
    callbacks = [h for h in app.handlers[0] if isinstance(h, CallbackQueryHandler)]
    patterns = [h.pattern.pattern for h in callbacks]
    assert r"^calv_appt:" in patterns
    assert r"^calv:" in patterns
    assert patterns.index(r"^calv_appt:") < patterns.index(r"^calv:")


def test_child_registers_edit_callbacks():
    from telegram.ext import CallbackQueryHandler

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        app = build_app("test")
    patterns = [h.pattern.pattern for h in app.handlers[0] if isinstance(h, CallbackQueryHandler)]
    assert r"^client_edit:\d+$" in patterns
    assert r"^owner_edit_accept:\d+$" in patterns
    assert r"^owner_edit_reject:\d+$" in patterns


def test_edit_reason_text_not_shadowed_by_catchall_text_handler():
    """PTB runs only ONE handler per group (break in process_update).

    The reason-text input must be registered in its own earlier group so the
    catch-all TEXT handlers (schedule time input, guidance, fallback) in group 0
    cannot swallow the typed reason. Otherwise the review with the submit button
    is     never shown.
    """
    from telegram.ext import MessageHandler

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        app = build_app("test")

    from src.handlers.edit.review import edit_reason_text_handler

    edit_groups = [
        group
        for group, handlers in app.handlers.items()
        for h in handlers
        if isinstance(h, MessageHandler) and h.callback is edit_reason_text_handler
    ]
    assert edit_groups, "edit_reason_text_handler not registered"
    group = edit_groups[0]
    assert group < 0, f"edit_reason_text_handler must be in a negative group, got {group}"
