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
    "blokade": ["blacklist"],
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
