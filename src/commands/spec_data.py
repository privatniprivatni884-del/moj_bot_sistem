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
        "book": "📅 Zakaži termin",
        "cancel_apt": "❌ Otkaži termin", "my_appts": "📅 Moji termini",
        "my_schedule": "🗓 Moj raspored", "my_services": "🛠 Moje usluge",
        "my_profile": "🧑‍🔧 Moj profil",
        "info": "ℹ️ Info", "language": "🌐 Jezik",
        # System commands
        "start": "🚀 Start", "help": "❓ Pomoć", "pomoc_nivo": "🔕 Pomoć nivo",
        "health": "💚 Health", "jezik": "🌐 Jezik", "online_placanje": "💳 Online plaćanje",
        "vlasnik_radnik": "👷 Vlasnik/radnik", "podesavanje": "⚙️ Podešavanja",
        "otkazi": "❌ Otkaži",
        # Business commands
        "dodaj_uslugu": "➕ Dodaj uslugu", "lista_usluga": "📋 Lista usluga",
        "obrisi_uslugu": "🗑️ Obriši uslugu", "dodaj_zaposlenog": "👤 Dodaj zaposlenog",
        "lista_zaposlenih": "👥 Lista zaposlenih", "ukloni_zaposlenog": "🗑️ Ukloni zaposlenog",
        "dodaj_uslugu_zaposlenom": "🔗 Usluga→Zaposleni", "povezi_usluge": "🔗 Poveži usluge",
        "raspored_zaposlenog": "🗓 Raspored zaposlenog", "dodaj_lokaciju": "📍 Dodaj lokaciju",
        "lista_lokacija": "📍 Lista lokacija", "obrisi_lokaciju": "🗑️ Obriši lokaciju",
        # Promo commands
        "dodaj_akciju": "🎁 Dodaj akciju", "lista_akcija": "🎁 Lista akcija",
        "obrisi_akciju": "🗑️ Obriši akciju",
        # Reports commands
        "izvestaj_dnevni": "📊 Dnevni izveštaj", "izvestaj_nedeljni": "📊 Nedeljni izveštaj",
        "izvestaj_mesecni": "📊 Mesečni izveštaj", "izvestaj_usluge": "📊 Izveštaj usluga",
        "izvestaj_zaposleni": "📊 Izveštaj zaposlenih",
        # Schedule commands
        "dodaj_termin": "➕ Dodaj termin", "promeni_termin": "🔄 Promeni termin",
        # Import commands
        "import_zaposleni": "📥 Import zaposlenih", "import_usluge": "📥 Import usluga",
        "import_termini": "📥 Import termina",
    },
    "en": {
        "termini": "📅 Appointments", "usluge": "🛠 Services",
        "izvestaji": "📊 Reports", "podesavanja": "⚙️ Settings",
        "book": "📅 Book",
        "cancel_apt": "❌ Cancel", "my_appts": "📅 My appointments",
        "my_schedule": "🗓 My schedule", "my_services": "🛠 My services",
        "my_profile": "🧑‍🔧 My profile",
        "info": "ℹ️ Info", "language": "🌐 Language",
        # System commands
        "start": "🚀 Start", "help": "❓ Help", "help_level": "🔕 Help level",
        "health": "💚 Health", "online_payment": "💳 Online payment",
        "owner_worker": "👷 Owner/worker", "setup": "⚙️ Setup",
        "cancel": "❌ Cancel",
        # Business commands
        "add_service": "➕ Add service", "list_services": "📋 List services",
        "remove_service": "🗑️ Remove service", "add_employee": "👤 Add employee",
        "list_employees": "👥 List employees", "remove_employee": "🗑️ Remove employee",
        "add_employee_service": "🔗 Service→Employee", "link_services": "🔗 Link services",
        "employee_schedule": "🗓 Employee schedule", "add_location": "📍 Add location",
        "list_locations": "📍 List locations", "remove_location": "🗑️ Remove location",
        # Promo commands
        "add_promo": "🎁 Add promo", "list_promos": "🎁 List promos",
        "remove_promo": "🗑️ Remove promo",
        # Reports commands
        "report_daily": "📊 Daily report", "report_weekly": "📊 Weekly report",
        "report_monthly": "📊 Monthly report", "report_services": "📊 Services report",
        "report_employees": "📊 Employees report",
        # Schedule commands
        "add_appointment": "➕ Add appointment", "change_appointment": "🔄 Change appointment",
        # Import commands
        "import_employees": "📥 Import employees", "import_services": "📥 Import services",
        "import_appointments": "📥 Import appointments",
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
