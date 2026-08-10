from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

_OWNER_SECTION_BUTTONS = [
    [("👤 Zaposleni", "sub:zaposleni"), ("🗓 Raspored", "sub:raspored")],
    [("📥 Uvoz/Izvoz", "sub:uvoz"), ("🚫 Blokade", "sub:blokade"), ("⚙️ Sistemsko", "sub:sistemsko")],
]


def _owner_back_button(section: str) -> InlineKeyboardMarkup:
    data = f"sub:back:{section}"
    return InlineKeyboardMarkup([[InlineKeyboardButton("← Nazad", callback_data=data)]])


def _termini_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Predstojeći termini", callback_data="sub:termini")],
        [InlineKeyboardButton("📅 Kalendar termina", callback_data="calv_appt:open")],
        [InlineKeyboardButton("❌ Zatvori", callback_data="sub:close")],
    ])


def _owner_podesavanja_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(lb, callback_data=cb) for lb, cb in r]
        for r in _OWNER_SECTION_BUTTONS
    ]
    buttons.append([InlineKeyboardButton("❌ Zatvori", callback_data="sub:close")])
    return InlineKeyboardMarkup(buttons)
