from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import ApplicationHandlerStop, CallbackQueryHandler, MessageHandler

# Import inside test functions to allow environment variable setup
# from src.bot.child.main import build_app


def _mock_cfg() -> MagicMock:
    cfg = MagicMock()
    cfg.bot.token_encrypted = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
    cfg.bot.token = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
    cfg.bot.owner_id = 123
    cfg.bot.owner_telegram_id = 123
    cfg.bot.services = []
    cfg.bot.schedule = []
    cfg.bot.locations = {}
    cfg.database = MagicMock()
    cfg.database.host = "localhost"
    cfg.database.port = 5432
    cfg.database.user = "bot"
    cfg.database.password = "password"
    cfg.database.database = "test"
    cfg.database.db_schema = "public"
    cfg.father = MagicMock()
    cfg.father.api_url = "http://127.0.0.1:8001"
    cfg.father.features = MagicMock()
    cfg.father.features.phase2_pick_father_lock = True
    cfg.father.features.phase2_experiment_indexes = False
    cfg.father.features.phase2_clone_idempotency = True
    cfg.father.features.phase2_exponential_backoff = True
    cfg.father.features.phase2_child_degradation = True
    cfg.father.features.phase2_migration = True
    cfg.godfather = MagicMock()
    cfg.godfather.features = MagicMock()
    cfg.godfather.features.phase2_pick_father_lock = True
    cfg.godfather.features.phase2_experiment_indexes = False
    cfg.godfather.features.phase2_clone_idempotency = True
    cfg.godfather.features.phase2_exponential_backoff = True
    cfg.godfather.features.phase2_child_degradation = True
    cfg.godfather.features.phase2_migration = True
    cfg.godfather.api_url = "http://127.0.0.1:8002"
    return cfg


def _handler_names(app) -> set[str]:
    names: set[str] = set()
    for h in app.handlers[0]:
        if hasattr(h, "commands"):
            names.update(h.commands)
    return names


def test_child_registers_commands_from_registry():
    from src.bot.child.main import build_app
    with patch("src.config.load_config", return_value=_mock_cfg()):
        app = build_app("test")
    names = _handler_names(app)
    assert "dodaj_uslugu" in names
    assert "pomoc" in names and "help" in names
    assert "otkazi" in names and "cancel" in names


def test_child_registers_calv_appt_handler_before_generic_calv():
    from src.bot.child.main import build_app

    with patch("src.config.load_config", return_value=_mock_cfg()):
        app = build_app("test")
    callbacks = [h for h in app.handlers[0] if isinstance(h, CallbackQueryHandler)]
    patterns = [h.pattern.pattern for h in callbacks]
    assert r"^calv_appt:" in patterns
    assert r"^calv:" in patterns
    assert patterns.index(r"^calv_appt:") < patterns.index(r"^calv:")


def test_child_registers_edit_callbacks():
    from src.bot.child.main import build_app

    with patch("src.config.load_config", return_value=_mock_cfg()):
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

    with patch("src.config.load_config", return_value=_mock_cfg()):
        from src.bot.child.main import build_app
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


def test_schedule_time_input_guard_in_negative_group():
    import os
    os.environ["BOT_MASTER_KEY"] = "test-master-key"
    os.environ["BOT_TOKEN_ENCRYPTED"] = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
    os.environ["GODFATHER_BOT_TOKEN"] = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"

    # Must import build_app AFTER setting env vars
    from src.bot.child.main import build_app

    with patch("src.database.get_engine", return_value=MagicMock()),          patch("src.database.init_schema", new=AsyncMock()):
        app = build_app("test")

    from src.handlers.schedule_override import _schedule_time_guard

    groups = [
        group
        for group, handlers in app.handlers.items()
        for h in handlers
        if isinstance(h, MessageHandler) and h.callback is _schedule_time_guard
    ]
    assert groups, "_schedule_time_guard not registered"
    assert groups[0] < 0, f"_schedule_time_guard must be in a negative group, got {groups[0]}"


def test_schedule_time_guard_raises_stop_when_handled():
    import asyncio

    from src.handlers.schedule_override import _schedule_time_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        with patch(
            "src.handlers.schedule_override.handle_schedule_time_input",
            new=AsyncMock(return_value=True),
        ):
            try:
                await _schedule_time_guard(update, context)
            except ApplicationHandlerStop:
                return True
        return False

    assert asyncio.run(run()) is True


def test_schedule_time_guard_passes_when_not_handled():
    import asyncio

    from src.handlers.schedule_override import _schedule_time_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        context.user_data = {}
        with patch(
            "src.handlers.schedule_override.handle_schedule_time_input",
            new=AsyncMock(return_value=False),
        ):
            await _schedule_time_guard(update, context)
        return True

    assert asyncio.run(run()) is True


def test_guidance_guard_in_group_zero_and_fallback_in_group_one():
    import os
    os.environ["BOT_MASTER_KEY"] = "test-master-key"
    os.environ["BOT_TOKEN_ENCRYPTED"] = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
    os.environ["GODFATHER_BOT_TOKEN"] = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"


    with patch("src.config.load_config", return_value=_mock_cfg()),          patch("src.database.get_engine", return_value=MagicMock()),          patch("src.database.init_schema", new=AsyncMock()):
        from src.bot.child.main import build_app
        app = build_app("test")

    from src.handlers.fallback import handle_fallback
    from src.handlers.guidance import _guidance_guard

    def _group_of(cb):
        for group, handlers in app.handlers.items():
            for h in handlers:
                if isinstance(h, MessageHandler) and h.callback is cb:
                    return group
        return None

    assert _group_of(_guidance_guard) == 0, "guidance guard mora biti u grupi 0"
    assert _group_of(handle_fallback) == 1, "fallback mora biti u grupi 1"


def test_guidance_guard_raises_stop_when_handled():
    import asyncio

    from src.handlers.guidance import _guidance_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        with patch(
            "src.handlers.guidance.handle_guidance_text",
            new=AsyncMock(return_value=True),
        ):
            try:
                await _guidance_guard(update, context)
            except ApplicationHandlerStop:
                return True
        return False

    assert asyncio.run(run()) is True


def test_guidance_guard_passes_when_not_handled():
    import asyncio

    from src.handlers.guidance import _guidance_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        with patch(
            "src.handlers.guidance.handle_guidance_text",
            new=AsyncMock(return_value=False),
        ):
            await _guidance_guard(update, context)
        return True

    assert asyncio.run(run()) is True


def test_import_pattern_does_not_match_appointment():
    import re

    assert re.match(r"^import_(?!appointment_)", "import_appointment_confirm") is None
    assert re.match(r"^import_(?!appointment_)", "import_confirm") is not None

    from src.handlers.bulk_import import import_callback_handler

    handler_pattern = import_callback_handler.pattern.pattern
    assert re.match(handler_pattern, "import_appointment_confirm") is None
    assert re.match(handler_pattern, "import_confirm") is not None


def test_menu_label_does_not_reach_fallback_group():
    """on_menu_text mora da zaustavi update da grupa 1 (fallback) ne odgovori duplo."""

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        from src.bot.child.main import build_app
        app = build_app("test")

    from src.bot.child.handlers import on_menu_text

    groups = [
        group
        for group, handlers in app.handlers.items()
        for h in handlers
        if isinstance(h, MessageHandler) and h.callback is on_menu_text
    ]
    assert groups, "on_menu_text not registered"
    assert 0 in groups, f"on_menu_text must be in group 0, got {groups}"


def test_on_menu_text_raises_stop_for_menu_label():
    """Svaki meni label koji handler obradi mora podići ApplicationHandlerStop."""
    import asyncio

    from src.bot.child.handlers import on_menu_text

    async def run():
        update = MagicMock()
        update.message = MagicMock()
        update.message.text = "ℹ️ Info"
        context = MagicMock()
        with (
            patch("src.bot.child.handlers._menu_action", return_value="info"),
            patch("src.bot.child.handlers._child.show_client_info", new=AsyncMock()),
        ):
            try:
                await on_menu_text(update, context)
            except ApplicationHandlerStop:
                return True
        return False

    assert asyncio.run(run()) is True


def test_guidance_guard_returns_without_stop_on_exception():
    """Kada handle_guidance_text baci izuzetak, guard mora da ga uhvati i ne raise-uje stop."""
    import asyncio

    from src.handlers.guidance import _guidance_guard

    async def run():
        update = MagicMock()
        context = MagicMock()
        with (
            patch(
                "src.handlers.guidance.handle_guidance_text",
                new=AsyncMock(side_effect=RuntimeError("boom")),
            ),
            patch("src.handlers.guidance.logger") as mock_logger,
        ):
            try:
                await _guidance_guard(update, context)
            except ApplicationHandlerStop:
                return False
            mock_logger.exception.assert_called_once()
        return True

    assert asyncio.run(run()) is True


def test_child_registers_help_toggle_command():
    from src.commands.help_toggle import cmd_help_toggle

    with patch("src.bot.child.load_config", return_value=_mock_cfg()):
        from src.bot.child.main import build_app
        app = build_app("test")
    callbacks = [
        h.callback
        for handlers in app.handlers.values()
        for h in handlers
        if h.callback is cmd_help_toggle
    ]
    assert callbacks, "cmd_help_toggle not registered"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, True),
        ("true", True),
        ("1", True),
        ("yes", True),
        (" FALSE ", False),
        ("0", False),
        ("no", False),
        ("off", False),
        ("", False),
    ],
)
def test_force_ipv4_env_flag(monkeypatch, raw, expected):
    from src.bot.child.main import _force_ipv4_enabled

    if raw is None:
        monkeypatch.delenv("TELEGRAM_FORCE_IPV4", raising=False)
    else:
        monkeypatch.setenv("TELEGRAM_FORCE_IPV4", raw)

    assert _force_ipv4_enabled() is expected

