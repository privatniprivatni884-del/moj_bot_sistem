from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.bot.child.ui_labels import BUTTON_LABELS

_OWNER_SECTION_BUTTONS = [
    [("employees", "sub:zaposleni"), ("schedule", "sub:raspored")],
    [("import_export", "sub:uvoz"), ("system", "sub:sistemsko")],
]


def _label(key: str, lang: str = "sr") -> str:
    return BUTTON_LABELS[key][lang]


def _owner_back_button(section: str) -> InlineKeyboardMarkup:
    data = f"sub:back:{section}"
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(_label("back"), callback_data=data)]]
    )


def _termini_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Predstojeći termini", callback_data="sub:termini")],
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
