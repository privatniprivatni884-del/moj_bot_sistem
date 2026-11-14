from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.bot.child.ui_labels import BUTTON_LABELS

_OWNER_SECTION_BUTTONS = [
    [("employees", "sub:zaposleni"), ("schedule", "sub:raspored")],
    [("import_export", "sub:uvoz"), ("system", "sub:sistemsko")],
]

_OWNER_CATEGORIES = {
    "termini": ["klijenti"],
    "usluge": ["usluge", "promo"],
    "izvestaji": ["izvestaji", "profil"],
    "zaposleni": ["zaposleni", "lokacije"],
    "raspored": ["raspored"],
    "uvoz": ["uvoz"],
    "sistemsko": ["sistem", "profil", "blacklist"],
}


def _owner_categories(section: str) -> list[str]:
    return _OWNER_CATEGORIES.get(section, [])


def _label(key: str, lang: str = "sr") -> str:
    return BUTTON_LABELS[key][lang]


def _termini_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Predstojeći termini", callback_data="sub:list_termini")],
        [InlineKeyboardButton("👤 Klijenti", callback_data="sub:termini")],
        [InlineKeyboardButton("🗓 Kalendar termina", callback_data="calv_appt:open")],
        [InlineKeyboardButton(_label("close"), callback_data="sub:close")],
    ])


def _owner_podesavanja_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(_label(lb), callback_data=cb) for lb, cb in r]
        for r in _OWNER_SECTION_BUTTONS
    ]
    buttons.append([InlineKeyboardButton(_label("close"), callback_data="sub:close")])
    return InlineKeyboardMarkup(buttons)


def _owner_glavni_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(_label("appointments"), callback_data="sub:glavni:termini"),
         InlineKeyboardButton(_label("services"), callback_data="sub:glavni:usluge")],
        [InlineKeyboardButton(_label("reports"), callback_data="sub:glavni:izvestaji"),
         InlineKeyboardButton(_label("settings"), callback_data="sub:glavni:podesavanja")],
        [InlineKeyboardButton(_label("close"), callback_data="sub:close")],
    ])


_LABEL_KEY_BY_COMMAND_ID = {
    "toggle_owner_worker": "owner_is_worker",
    # Business commands
    "add_service": "add_service",
    "list_services": "list_services",
    "remove_service": "remove_service",
    "add_employee": "add_employee",
    "list_employees": "list_employees",
    "remove_employee": "remove_employee",
    "add_employee_service": "add_employee_service",
    "link_services": "link_services",
    "employee_schedule": "employee_schedule",
    "add_location": "add_location",
    "list_locations": "list_locations",
    "remove_location": "remove_location",
    # Promo commands
    "notify_clients": "notify_clients",
    "promotion": "promotion",
    "add_promotion": "add_promotion",
    "list_promotions": "list_promotions",
    "remove_promotion": "remove_promotion",
    # Reports commands
    "daily_report": "daily_report",
    "statistics": "statistics",
    "weekly_report": "weekly_report",
    "monthly_report": "monthly_report",
    "izvestaj_usluge": "services_report",
    "izvestaj_raspored": "schedule_report",
    "izvestaj_zaposleni": "employees_report",
    # Schedule commands
    "add_appointment": "add_appointment",
    "change_appointment": "change_appointment",
    "working_day": "working_day",
    "non_working_day": "non_working_day",
    "non_working_period": "non_working_period",
    "modify_day": "modify_day",
    "schedule_override": "schedule_override",
    "delete_override": "delete_override",
    # Import commands
    "import": "import",
    "export": "export",
    "import_log": "import_log",
    "cancel_import": "cancel_import",
    "template_csv": "template_csv",
    "template_json": "template_json",
    "import_appointments": "import_appointments",
    "import_appointments_log": "import_appointments_log",
    "cancel_appointments_import": "cancel_appointments_import",
    # Profile commands
    "profile": "profile",
    "profile_completeness": "profile_completeness",
    # System commands
    "online_placanje": "online_placanje",
    "setup": "podesavanje",
    # Client commands
    "client": "client",
    "my_clients": "my_clients",
    "mark_arrival": "mark_arrival",
    "client_search": "client_search",
    "unmet_requests": "unmet_requests",
    # Business commands (Serbian IDs)
    "dodaj_uslugu_zaposlenom": "add_employee_service",
    "povezi_usluge": "link_services",
}


def _command_label(spec) -> str:
    key = _LABEL_KEY_BY_COMMAND_ID.get(spec.id, spec.id)
    label = BUTTON_LABELS.get(key, {}).get("sr")
    return label or f"/{spec.names.get('sr', spec.id)}"


def _owner_command_keyboard(section: str) -> InlineKeyboardMarkup | None:
    from src.commands.spec_data_child import CHILD_COMMANDS

    categories = _owner_categories(section)
    buttons = []
    for spec in CHILD_COMMANDS:
        if not spec.owner_only:
            continue
        if spec.category not in categories:
            continue
        data = f"cmdw:{spec.id}" if spec.params else f"cmdw:exec:{spec.id}"
        buttons.append([InlineKeyboardButton(_command_label(spec), callback_data=data)])
    if not buttons:
        return None
    buttons.append([InlineKeyboardButton(_label("back"), callback_data=f"sub:back:{section}")])
    buttons.append([InlineKeyboardButton(_label("close"), callback_data="sub:close")])
    return InlineKeyboardMarkup(buttons)
