from __future__ import annotations

from src.commands.registry import CommandRegistry, CommandSpec
from src.commands.spec_data_child import CHILD_COMMANDS
from src.commands.spec_data_godfather import GODFATHER_COMMANDS

COMMANDS: list[CommandSpec] = CHILD_COMMANDS + GODFATHER_COMMANDS

registry: CommandRegistry = CommandRegistry(COMMANDS)

MENU_LABELS: dict[str, dict[str, str]] = {
    "sr": {
        "termini": "📅 Termini", "usluge": "🛠 Usluge",
        "izvestaji": "📊 Izveštaji", "podesavanja": "⚙️ Podešavanja",
        "services": "📋 Usluge", "book": "📅 Zakaži termin",
        "cancel_apt": "❌ Otkaži termin", "my_appts": "📅 Moji termini",
        "my_schedule": "🗓 Moj raspored", "my_services": "🛠 Moje usluge",
        "my_profile": "🧑‍🔧 Moj profil",
        "info": "ℹ️ Info", "language": "🌐 Jezik",
    },
    "en": {
        "termini": "📅 Appointments", "usluge": "🛠 Services",
        "izvestaji": "📊 Reports", "podesavanja": "⚙️ Settings",
        "services": "📋 Services", "book": "📅 Book appointment",
        "cancel_apt": "❌ Cancel appointment", "my_appts": "📅 My appointments",
        "my_schedule": "🗓 My schedule", "my_services": "🛠 My services",
        "my_profile": "🧑‍🔧 My profile",
        "info": "ℹ️ Info", "language": "🌐 Language",
    },
}

MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [["termini", "usluge"], ["izvestaji", "podesavanja"]],
    "employee": [["my_schedule", "my_appts"], ["my_services", "my_profile"]],
    "client": [
        ["services", "book"],
        ["cancel_apt", "my_appts"],
        ["info", "language"],
    ],
}
