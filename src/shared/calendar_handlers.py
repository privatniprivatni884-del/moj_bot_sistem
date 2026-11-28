"""Shared calendar and schedule handlers to break circular imports."""

from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def _handle_calendar_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle calendar date selection."""
    if not update.callback_query:
        return
    if not context.user_data:
        return
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        if update.callback_query and update.callback_query.message:
            await update.callback_query.edit_message_text("Otkazano.")
        return
    d = result[0]
    action = context.user_data.pop("calendar_action", None)

    if action == "non_working_day":
        if not d:
            return
        if d < date.today():
            if update.callback_query and update.callback_query.message:
                await update.callback_query.edit_message_text("Ne možete dodati izuzetak u prošlost.")
            return
        if context.user_data:
            context.user_data["calendar_action"] = "non_working_day"
        if update.callback_query and update.callback_query.message:
            await update.callback_query.edit_message_text(
                f"Izabrali ste: {d.strftime('%d.%m.%Y')}\nUnesite razlog (opciono):"
            )
    elif action == "period":
        if not context.user_data.get("calendar_period_start"):
            if context.user_data:
                context.user_data["calendar_period_start"] = d
            if update.callback_query and update.callback_query.message:
                await update.callback_query.edit_message_text(
                    f"Početak perioda: {d.strftime('%d.%m.%Y')}\nIzaberite kraj perioda:"
                )
        else:
            start = context.user_data.pop("calendar_period_start")
            end = d
            if end < start:
                start, end = end, start
            if context.user_data:
                context.user_data["calendar_period"] = (start, end)
            if update.callback_query and update.callback_query.message:
                await update.callback_query.edit_message_text(
                    f"Period: {start.strftime('%d.%m.%Y')} - {end.strftime('%d.%m.%Y')}\nUnesite razlog:"
                )
            if context.user_data:
                context.user_data["calendar_action"] = "period"
    elif action == "working_day":
        if not d:
            return
        if context.user_data:
            context.user_data["calendar_action"] = "working_day"
            context.user_data["working_day_date"] = d
        if update.callback_query and update.callback_query.message:
            await update.callback_query.edit_message_text(
                f"Izabran dan: {d.strftime('%d.%m.%Y')}\nUnesite vreme početka i kraja (HH:MM-HH:MM):"
            )
        # The schedule_period module will handle the time input
    elif action == "override_detail":
        # Handle override detail selection
        pass
    elif action == "override_text_list":
        # Handle text list selection
        pass


async def _handle_working_day_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Handle working day date selection."""
    if not context.user_data:
        return False
    if "calendar_result" not in context.user_data:
        return False
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        if update.callback_query and update.callback_query.message:
            await update.callback_query.edit_message_text("Otkazano.")
        return False
    d = result[0]
    if d < date.today():
        if update.callback_query and update.callback_query.message:
            await update.callback_query.edit_message_text("Ne možete dodati izuzetak u prošlost.")
        return False
    if context.user_data:
        context.user_data["working_day_date"] = d
        context.user_data["calendar_action"] = "working_day"
    if update.callback_query and update.callback_query.message:
        await update.callback_query.edit_message_text(
            f"Izabran dan: {d.strftime('%d.%m.%Y')}\nUnesite vreme početka i kraja (HH:MM-HH:MM):"
        )
    # The schedule_period module will handle the time input
    return True
