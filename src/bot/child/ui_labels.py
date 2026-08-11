from __future__ import annotations

from telegram import InlineKeyboardMarkup


def close_markup() -> InlineKeyboardMarkup:
    from telegram import InlineKeyboardButton

    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(BUTTON_LABELS["close"]["sr"], callback_data="sub:close")]]
    )


BUTTON_LABELS: dict[str, dict[str, str]] = {
    "appointments": {"sr": "📅 Termini", "en": "📅 Appointments"},
    "services": {"sr": "🛠 Usluge", "en": "🛠 Services"},
    "reports": {"sr": "📊 Izveštaji", "en": "📊 Reports"},
    "settings": {"sr": "⚙️ Podešavanja", "en": "⚙️ Settings"},
    "my_schedule": {"sr": "🗓 Moj raspored", "en": "🗓 My schedule"},
    "my_appointments": {"sr": "📅 Moji termini", "en": "📅 My appointments"},
    "my_services": {"sr": "🛠 Moje usluge", "en": "🛠 My services"},
    "book": {"sr": "📅 Zakaži termin", "en": "📅 Book"},
    "cancel": {"sr": "❌ Otkaži termin", "en": "❌ Cancel"},
    "employees": {"sr": "👤 Zaposleni", "en": "👤 Employees"},
    "schedule": {"sr": "🗓 Raspored", "en": "🗓 Schedule"},
    "import_export": {"sr": "📥 Uvoz/Izvoz", "en": "📥 Import/Export"},
    "system": {"sr": "⚙️ Sistemsko", "en": "⚙️ System"},
    "confirm": {"sr": "✅ Potvrdi", "en": "✅ Confirm"},
    "apply": {"sr": "✅ Primeni", "en": "✅ Apply"},
    "back": {"sr": "◀️ Nazad", "en": "◀️ Back"},
    "close": {"sr": "❌ Zatvori", "en": "❌ Close"},
    "cancel_action": {"sr": "❌ Odustani", "en": "❌ Cancel"},
    "add_employee": {"sr": "👤 Dodaj zaposlenog", "en": "👤 Add employee"},
    "remove_employee": {"sr": "🗑 Ukloni zaposlenog", "en": "🗑 Remove employee"},
    "list_employees": {"sr": "📋 Lista zaposlenih", "en": "📋 List employees"},
    "add_service": {"sr": "➕ Dodaj uslugu", "en": "➕ Add service"},
    "remove_service": {"sr": "🗑 Ukloni uslugu", "en": "🗑 Remove service"},
    "list_services": {"sr": "📋 Lista usluga", "en": "📋 List services"},
    "block": {"sr": "🚫 Blokiraj", "en": "🚫 Block"},
    "unblock": {"sr": "✅ Odblokiraj", "en": "✅ Unblock"},
    "list_blocked": {"sr": "📋 Lista blokiranih", "en": "📋 Blocked list"},
    "add_location": {"sr": "➕ Dodaj lokaciju", "en": "➕ Add location"},
    "list_locations": {"sr": "📋 Lista lokacija", "en": "📋 List locations"},
    "remove_location": {"sr": "🗑 Ukloni lokaciju", "en": "🗑 Remove location"},
    "statistics": {"sr": "📊 Statistika", "en": "📊 Statistics"},
    "daily_report": {"sr": "📈 Dnevni izveštaj", "en": "📈 Daily report"},
    "import": {"sr": "📥 Uvoz", "en": "📥 Import"},
    "undo_import": {"sr": "↩️ Poništi uvoz", "en": "↩️ Undo import"},
    "undo_import_appointments": {"sr": "↩️ Poništi uvoz termina", "en": "↩️ Undo appointment import"},
    "notifications": {"sr": "🔔 Obaveštenja", "en": "🔔 Notifications"},
    "profile": {"sr": "👤 Profil", "en": "👤 Profile"},
    "owner_is_worker": {"sr": "🧑‍🔧 Ja sam i radnik", "en": "🧑‍🔧 I am also a worker"},
    "any_employee": {"sr": "📋 Bilo ko", "en": "📋 Anyone"},
    "done": {"sr": "✅ Gotovo", "en": "✅ Done"},
    "send_proposal": {"sr": "✅ Pošalji predlog", "en": "✅ Send proposal"},
    "accept": {"sr": "✅ Prihvati", "en": "✅ Accept"},
    "reject": {"sr": "❌ Odbij", "en": "❌ Reject"},
    "recurring_single": {"sr": "🔸 Samo ovaj", "en": "🔸 Only this"},
    "recurring_all": {"sr": "🔹 Sve buduće", "en": "🔹 All upcoming"},
    "text_list": {"sr": "📋 Tekst lista", "en": "📋 Text list"},
    "add": {"sr": "✅ Dodaj", "en": "✅ Add"},
    "merge": {"sr": "🔀 Merge (dodaj)", "en": "🔀 Merge (add)"},
    "replace": {"sr": "♻️ Replace (zameni)", "en": "♻️ Replace"},
    "merge_lenient": {"sr": "🔀 Merge + Lenient", "en": "🔀 Merge + Lenient"},
    "template_csv": {"sr": "📄 CSV Template", "en": "📄 CSV Template"},
    "template_json": {"sr": "🧾 JSON Template", "en": "🧾 JSON Template"},
    "help_guide": {"sr": "📖 Uputstvo", "en": "📖 Help"},
    "import_action": {"sr": "✅ Uvezi", "en": "✅ Import"},
    "pay_yes": {"sr": "💳 Da, želim da platim", "en": "💳 Yes, I want to pay"},
    "pay_no": {"sr": "❌ Ne, hvala", "en": "❌ No, thanks"},
    "import_employees": {"sr": "👥 Zaposleni i raspored", "en": "👥 Employees & schedule"},
    "import_promotions": {"sr": "🎯 Promocije", "en": "🎯 Promotions"},
    "import_services": {"sr": "💼 Usluge", "en": "💼 Services"},
    "promo_percent": {"sr": "📉 Procenat (npr. 10%)", "en": "📉 Percent (e.g. 10%)"},
    "promo_amount": {"sr": "💶 Fiksni iznos (npr. 5)", "en": "💶 Fixed amount (e.g. 5)"},
    "promo_fixed_price": {"sr": "🏷 Konkretna cena", "en": "🏷 Specific price"},
}
