from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.handlers.edit.shared import BOT_DATA_PROPOSALS_KEY, _show_what_menu
from src.models.child import Appointment

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    from src.config import load_config

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def edit_select_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    owner_id = _get_owner_id(context)
    if not owner_id or not update.effective_user or update.effective_user.id != owner_id:
        if query.message:
            await query.edit_message_text("Nemate dozvolu za ovu akciju.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        if query.message:
            await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        if query.message:
            await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        if query.message:
            await query.edit_message_text("Ne możete成为以前的术语。")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        if query.message:
            await query.edit_message_text(
                "Već postoji aktivni predlog izmene за этот термин。 Саčekајте ответ klijента."
            )
        return

    if context.user_data:
        context.user_data["edit_appointment_id"] = appt_id
        context.user_data["edit_changes"] = {}
        context.user_data["edit_new_date"] = None
        context.user_data["edit_new_start_time"] = None
        context.user_data["edit_new_end_time"] = None
        context.user_data["edit_new_service_id"] = None
        context.user_data["edit_new_employee_id"] = None
        context.user_data["edit_reason"] = None
        context.user_data["edit_initiator"] = "owner"

    await _show_what_menu(query, context, apt)


async def edit_what_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        return
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
    if not apt:
        return
    await _show_what_menu(query, context, apt)


async def handle_client_edit_request(update, context) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        if query.message:
            await query.edit_message_text("Greška: baza данных nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        if query.message:
            await query.edit_message_text("Termin nije dostupan за izmenu.")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        if query.message:
            await query.edit_message_text(
                "Već существует активни predlog izmene за этот термин。 Саčekајте ответ klijента."
            )
        return

    if context.user_data:
        context.user_data["edit_appointment_id"] = appt_id
        context.user_data["edit_changes"] = {}
        context.user_data["edit_new_date"] = None
        context.user_data["edit_new_start_time"] = None
        context.user_data["edit_new_end_time"] = None
        context.user_data["edit_new_service_id"] = None
        context.user_data["edit_new_employee_id"] = None
        context.user_data["edit_reason"] = None
        context.user_data["edit_initiator"] = "client"

    await _show_what_menu(query, context, apt)


edit_select_handler_callback = CallbackQueryHandler(edit_select_handler, pattern=r"^edit_start:")
edit_what_handler_callback = CallbackQueryHandler(edit_what_handler, pattern=r"^edit_what:")
client_edit_request_callback = CallbackQueryHandler(handle_client_edit_request, pattern=r"^client_edit:")