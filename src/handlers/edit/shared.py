"""Shared constants and utilities for edit handlers to break circular imports.

This module contains shared constants and functions used by edit handlers
to break circular imports between select.py, change.py, client.py, and submit.py.
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.models.child import Appointment
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

BOT_DATA_PROPOSALS_KEY = "_edit_proposals"

__all__ = ["BOT_DATA_PROPOSALS_KEY", "show_what_menu", "_label"]


async def show_what_menu(query, context, apt) -> None:
    """Show the edit menu for an appointment."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    changes = context.user_data.get("edit_changes", {})
    date_label = "\u2705 " if apt.edit_changes.get("date") else ""
    svc_label = "\u2705 " if apt.edit_changes.get("service") else ""
    emp_label = "\u2705 " if apt.edit_changes.get("employee") else ""
    lines = [
        "Izmena termina",
        "",
        "\u0160ta \u017eelite da izmenite?",
        "",
        f"Trenutno: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
    ]
    kb = [
        [
            InlineKeyboardButton(
                f"{date_label}\U0001f4c5 Datum/Vreme", callback_data=f"edit_date:{apt.id}"
            )
        ],
        [InlineKeyboardButton(f"{svc_label}\U0001f6e0 Usluga", callback_data=f"edit_svc:{apt.id}")],
        [
            InlineKeyboardButton(
                f"{emp_label}\U0001f464 Zaposleni", callback_data=f"edit_emp:{apt.id}"
            )
        ],
        [InlineKeyboardButton(_label("done"), callback_data=f"edit_done:{apt.id}")],
        [
            InlineKeyboardButton(
                _label("cancel_action"), callback_data=f"edit_cancel:{apt.id}"
            )
        ],
    ]
    await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS
    return BUTTON_LABELS[key]["sr"]