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
    assert "cancel" in names and "otkazi" in names


def test_conversation_entry_points_use_registry_names():
    assert "promeni_rezim" in registry.names("toggle_father")
    assert "propagiraj" in registry.names("propagate")
