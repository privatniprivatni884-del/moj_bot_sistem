from __future__ import annotations

from src.commands.registry import CommandRegistry, CommandSpec
from src.commands.spec_data_child import CHILD_COMMANDS
from src.commands.spec_data_godfather import GODFATHER_COMMANDS

COMMANDS: list[CommandSpec] = CHILD_COMMANDS + GODFATHER_COMMANDS

registry: CommandRegistry = CommandRegistry(COMMANDS)

# Label-i isključivo za KEYBOARD akcije iz MENU_LAYOUT (12 komada).
# Legacy command label-i (dodaj_uslugu, help, izvestaji...) OVISNI o komandnom
# registry-u (COMMANDS spec.names + _command_label) — bili su mrtvi podaci u
# MENU_LABELS (debt-sweep Task 4: 68 orphan label-a obrisano; build_menu +
# check_labels konzistentnost LAYOUT⊆LABELS ostaje).
MENU_LABELS: dict[str, dict[str, str]] = {
    "sr": {
        "termini": "📅 Termini", "usluge": "🛠 Usluge",
        "izvestaji": "📊 Izveštaji", "podesavanja": "⚙️ Podešavanja",
        "book": "📅 Zakaži termin",
        "cancel_apt": "❌ Otkaži termin", "my_appts": "📅 Moji termini",
        "my_schedule": "🗓 Moj raspored", "my_services": "🛠 Moje usluge",
        "my_profile": "🧑‍🔧 Moj profil",
        "info": "ℹ️ Info", "language": "🌐 Jezik",
    },
    "en": {
        # "📅 Appointments" (ORIGINALNA vrednost — Task 4 trim je bio
        # behavior-preserving; "Slots" je bila moja greška u prepisu, uhvatio
        # je test_ui_labels shared-concepts par u finalnom suite poređenju)
        "termini": "📅 Appointments", "usluge": "🛠 Services",
        "izvestaji": "📊 Reports", "podesavanja": "⚙️ Settings",
        "book": "📅 Book",
        "cancel_apt": "❌ Cancel", "my_appts": "📅 My appointments",
        "my_schedule": "🗓 My schedule", "my_services": "🛠 My services",
        "my_profile": "🧑‍🔧 My profile",
        "info": "ℹ️ Info", "language": "🌐 Language",
    },
}

MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [["termini", "usluge"], ["izvestaji", "podesavanja"]],
    "employee": [["my_schedule", "my_appts"], ["my_services", "my_profile"]],
    "client": [
        ["usluge", "book"],
        ["cancel_apt", "my_appts"],
        ["info", "language"],
    ],
}
