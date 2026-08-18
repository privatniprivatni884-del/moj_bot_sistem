from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from telegram.ext import CommandHandler, MessageHandler

from src.commands.spec_data import registry
from src.commands.wiring import cmd_unknown, register_commands, register_unknown_command


class FakeApp:
    def __init__(self) -> None:
        self.handlers: list = []

    def add_handler(self, handler, group: int = 0) -> None:
        self.handlers.append((handler, group))


def test_register_child_commands():
    app = FakeApp()
    register_commands(app, "child")
    names: set[str] = set()
    for handler, _ in app.handlers:
        assert isinstance(handler, CommandHandler)
        names.update(handler.commands)
    assert "dodaj_uslugu" in names
    assert "pomoc" in names and "help" in names
    assert "otkazi" in names and "cancel" in names


def test_register_godfather_commands():
    app = FakeApp()
    register_commands(app, "godfather")
    names: set[str] = set()
    for handler, _ in app.handlers:
        names.update(handler.commands)
    assert "pregled" in names and "dashboard" in names


def test_conversation_specs_not_registered_as_plain_handlers():
    app = FakeApp()
    register_commands(app, "godfather")
    names: set[str] = set()
    for handler, _ in app.handlers:
        names.update(handler.commands)
    for cid in ("toggle_father", "propagate", "cancel"):
        for name in registry.names(cid):
            assert name not in names, name
    assert "pregled" in names


def test_owner_commands_wrapped():
    app = FakeApp()
    register_commands(app, "child")
    by_name = {}
    for handler, _ in app.handlers:
        for name in handler.commands:
            by_name[name] = handler
    add_service = registry.get("add_service")
    assert by_name["dodaj_uslugu"].callback is not add_service.handler
    help_spec = registry.get("help")
    assert by_name["pomoc"].callback is help_spec.handler


async def test_cmd_unknown_replies_localized():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    await cmd_unknown(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "Nepoznata komanda" in text


async def test_param_commands_route_through_wizard():
    from unittest.mock import patch

    update = MagicMock()
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.commands.wiring.require_owner", side_effect=lambda f: f),
        patch("src.handlers.command_wizard.start_command_wizard", new=AsyncMock()) as mock_start,
    ):
        app = FakeApp()
        register_commands(app, "child")
        by_name = {}
        for handler, _ in app.handlers:
            for name in handler.commands:
                by_name[name] = handler
        client = registry.get("client")
        assert by_name["klijent"].callback is not client.handler
        await by_name["klijent"].callback(update, context)
    mock_start.assert_awaited_once_with(update, context, "client")


def test_register_unknown_command_in_group_10():
    app = FakeApp()
    register_unknown_command(app)
    assert len(app.handlers) == 1
    handler, group = app.handlers[0]
    assert isinstance(handler, MessageHandler)
    assert group == 10
