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
    query = update.callback_query
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        await update.callback_query.edit_message_text("Otkazano.")
        return
    d = result[0]
    action = context.user_data.pop("calendar_action", None)

    if action == "non_working_day":
        if not d:
            return
        if d < date.today():
            await update.callback_query.edit_message_text("Ne možete dodati izuzetak u prošlost.")
            return
        context.user_data["calendar_action"] = "non_working_day"
        await update.callback_query.edit_message_text(
            f"Izabrali ste: {d.strftime('%d.%m.%Y')}\nUnesite razlog (opciono):"
        )
    elif action == "period":
        if not context.user_data.get("calendar_period_start"):
            context.user_data["calendar_period_start"] = d
            await update.callback_query.edit_message_text(
                f"Početak perioda: {d.strftime('%d.%m.%Y')}\nIzaberite kraj perioda:"
            )
        else:
            start = context.user_data.pop("calendar_period_start")
            end = d
            if end < start:
                start, end = end, start
            context.user_data["calendar_period"] = (start, end)
            await update.callback_query.edit_message_text(
                f"Period: {start.strftime('%d.%m.%Y')} - {end.strftime('%d.%m.%Y')}\nUnesite razlog:"
            )
            context.user_data["calendar_action"] = "period"
    elif action == "working_day":
        if not d:
            return
        context.user_data["calendar_action"] = "working_day"
        context.user_data["working_day_date"] = d
        from src.handlers.schedule_period import start_schedule_time_input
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


async def _handle_period_pick(update, context):
    """Handle period date selection."""
    query = update.callback_query
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        await update.callback_query.edit_message_text("Otkazano.")
        return
    d = result[0]
    action = context.user_data.pop("calendar_action", None)

    if action == "period" and not context.user_data.get("calendar_period_start"):
        context.user_data["calendar_period_start"] = d
        await update.callback_query.edit_message_text(
            f"Početak perioda: {d.strftime('%d.%m.%Y')}\nIzaberite kraj perioda:"
        )
    elif action == "period" and context.user_data.get("calendar_period_start"):
        start = context.user_data.pop("calendar_period_start")
        end = d
        if end < start:
            start, end = end, start
        context.user_data["calendar_period"] = (start, end)
        await update.callback_query.edit_message_text(
            f"Period: {start.strftime('%d.%m.%Y')} - {d.strftime('%d.%m.%Y')}\nUnesite razlog:"
        )
        context.user_data["calendar_action"] = "period"


async def _handle_working_day_pick(update, context):
    """Handle working day date selection."""
    query = update.callback_query
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        await update.callback_query.edit_message_text("Otkazano.")
        return
    d = result[0]
    if d < date.today():
        await update.callback_query.edit_message_text("Ne možete dodati izuzetak u prošlost.")
        return
    context.user_data["working_day_date"] = d
    context.user_data["calendar_action"] = "working_day"
    from src.handlers.schedule_period import start_schedule_time_input
    await update.callback_query.edit_message_text(
        f"Izabran dan: {d.strftime('%d.%m.%Y')}\nUnesite vreme početka i kraja (HH:MM-HH:MM):"
    )
    # The schedule_period module will handle the time input
    return True


async def _handle_period_pick(update, context):
    """Handle period date pick (start and end)."""
    query = update.callback_query
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        await update.callback_query.edit_message_text("Otkazano.")
        return
    d = result[0]
    action = context.user_data.pop("calendar_action", None)

    if action == "period" and not context.user_data.get("calendar_period_start"):
        context.user_data["calendar_period_start"] = d
        await update.callback_query.edit_message_text(
            f"Početak perioda: {d.strftime('%d.%m.%Y')}\nIzaberite kraj perioda:"
        )
    elif action == "period" and context.user_data.get("calendar_period_start"):
        start = context.user_data.pop("calendar_period_start")
        end = d
        if end < start:
            start, end = end, start
        context.user_data["calendar_period"] = (start, end)
        await update.callback_query.edit_message_text(
            f"Period: {start.strftime('%d.%m.%Y')} - {d.strftime('%d.%m.%Y')}\nUnesite razlog:"
        )
        context.user_data["calendar_action"] = "period"