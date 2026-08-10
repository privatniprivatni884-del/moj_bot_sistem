from __future__ import annotations

import logging
from datetime import date, timedelta

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


def _back_data(has_location: bool = False, has_employee: bool = False) -> str:
    if has_location:
        return "book_back_locations"
    if has_employee:
        return "book_back_employees"
    return "book_back_services"


def _build_service_keyboard(services: list, price_texts: list[str] | None = None) -> InlineKeyboardMarkup:
    buttons = []
    for i, s in enumerate(services):
        label = f"{s.name} — {s.duration_minutes}min"
        price_s = price_texts[i] if price_texts and i < len(price_texts) else ""
        if price_s:
            label += f" ({price_s})"
        buttons.append([InlineKeyboardButton(label, callback_data=f"svc:{i}")])
    buttons.append([InlineKeyboardButton(_label("cancel_action"), callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _build_date_keyboard(
    days_ahead: int = 14,
    has_employee: bool = False,
    has_location: bool = False,
    schedule: list | None = None,
) -> InlineKeyboardMarkup:
    today = date.today()
    working_days = {s.day_of_week for s in schedule} if schedule else None
    buttons = []
    row = []
    shown = 0
    i = 0
    while shown < days_ahead and i < days_ahead * 7:
        d = today + timedelta(days=i)
        i += 1
        if working_days is not None and d.weekday() not in working_days:
            continue
        label = d.strftime("%d.%m")
        row.append(InlineKeyboardButton(label, callback_data=f"date:{d.isoformat()}"))
        shown += 1
        if len(row) == 4:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(
        [InlineKeyboardButton(_label("back"), callback_data=_back_data(has_location, has_employee))]
    )
    buttons.append([InlineKeyboardButton(_label("cancel_action"), callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _build_slot_keyboard(
    slots: list, has_employee: bool = False, has_location: bool = False
) -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for s in slots:
        label = s.start.strftime("%H:%M")
        row.append(InlineKeyboardButton(label, callback_data=f"slot:{s.start.isoformat()}"))
        if len(row) == 4:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(
        [InlineKeyboardButton(_label("back"), callback_data=_back_data(has_location, has_employee))]
    )
    buttons.append([InlineKeyboardButton(_label("cancel_action"), callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _build_employee_keyboard(employees: list, is_bilo_ko: bool = True) -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(e.name, callback_data=f"emp:{e.id}")] for e in employees]
    if is_bilo_ko:
        buttons.append([InlineKeyboardButton(_label("any_employee"), callback_data="emp:any")])
    buttons.append([InlineKeyboardButton(_label("back"), callback_data="book_back_services")])
    buttons.append([InlineKeyboardButton(_label("cancel_action"), callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _build_location_keyboard(locations: list, has_employee: bool = False) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(loc.name, callback_data=f"loc:{loc.name}")] for loc in locations
    ]
    back_data = "book_back_employees" if has_employee else "book_back_services"
    buttons.append([InlineKeyboardButton(_label("back"), callback_data=back_data)])
    buttons.append([InlineKeyboardButton(_label("cancel_action"), callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _build_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(_label("confirm"), callback_data="book_confirm")],
            [InlineKeyboardButton(_label("back"), callback_data="book_back_slots")],
            [InlineKeyboardButton(_label("cancel_action"), callback_data="book_cancel")],
        ]
    )
