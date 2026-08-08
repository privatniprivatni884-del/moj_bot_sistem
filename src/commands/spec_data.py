from __future__ import annotations

from src.commands.registry import CommandRegistry, CommandSpec
from src.commands.spec_data_child import CHILD_COMMANDS
from src.commands.spec_data_godfather import GODFATHER_COMMANDS

COMMANDS: list[CommandSpec] = CHILD_COMMANDS + GODFATHER_COMMANDS

registry: CommandRegistry = CommandRegistry(COMMANDS)

MENU_LABELS: dict[str, dict[str, str]] = {
    "sr": {
        "services": "📋 Usluge", "book": "📅 Zakaži termin",
        "cancel_apt": "❌ Otkaži termin", "my_appts": "📅 Moji termini",
        "owner_services": "🛠 Usluge", "reports": "📊 Izveštaji",
        "settings": "⚙️ Podešavanja", "my_schedule": "🗓 Moj raspored",
        "my_services": "🛠 Moje usluge",
    },
    "en": {
        "services": "📋 Services", "book": "📅 Book appointment",
        "cancel_apt": "❌ Cancel appointment", "my_appts": "📅 My appointments",
        "owner_services": "🛠 Services", "reports": "📊 Reports",
        "settings": "⚙️ Settings", "my_schedule": "🗓 My schedule",
        "my_services": "🛠 My services",
    },
}

MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [["services", "book", "cancel_apt"], ["my_appts", "owner_services", "reports"], ["settings"]],
    "employee": [["my_schedule", "my_appts"], ["my_services"]],
    "client": [["services", "book", "cancel_apt"]],
}
