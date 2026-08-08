from telegram.ext import CommandHandler, ConversationHandler

from src.commands.registry import registry
from src.godfather.telegram import register_handlers


class FakeApp:
    def __init__(self):
        self.handlers = []

    def add_handler(self, h, group=0):
        self.handlers.append(h)


def test_godfather_commands_registered():
    app = FakeApp()
    register_handlers(app)
    names = set()
    for h in app.handlers:
        if hasattr(h, "commands"):
            names.update(h.commands)
    assert "pregled" in names and "dashboard" in names
    assert "lista_botova" in names
    fallback_names = set()
    for h in app.handlers:
        if isinstance(h, ConversationHandler):
            for f in h.fallbacks:
                fallback_names.update(f.commands)
    assert "otkazi" in fallback_names and "cancel" in fallback_names


def test_conversation_entry_points_use_registry_names():
    assert "promeni_rezim" in registry.names("toggle_father")
    assert "propagiraj" in registry.names("propagate")


def test_conversation_commands_not_plain_commandhandlers():
    app = FakeApp()
    register_handlers(app)
    plain: set[str] = set()
    for h in app.handlers:
        if isinstance(h, CommandHandler):
            plain.update(h.commands)
    for cid in ("toggle_father", "propagate", "cancel"):
        for name in registry.names(cid):
            assert name not in plain, name


def test_conversation_entry_points_are_conversationhandlers():
    app = FakeApp()
    register_handlers(app)
    for cid in ("toggle_father", "propagate"):
        first_name = registry.names(cid)[0]
        conv = [
            h
            for h in app.handlers
            if isinstance(h, ConversationHandler)
            and any(first_name in ep.commands for ep in h.entry_points)
        ]
        assert conv, f"nema ConversationHandler za {first_name}"
