from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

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
    query = update.callback_query
    if not query:
        return
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    owner_id = _get_owner_id(context)
    if not owner_id or update.effective_user is None or update.effective_user.id != owner_id:
        await query.edit_message_text("Nemate dozvolu za ovu akciju.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greska: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        await query.edit_message_text("Ne mozete postati prosle termine.")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        await query.edit_message_text(
            "Vec postoji aktivni predlog izmene za ovaj termin. Sacekajte odgovor klijenta."
        )
        return

    if context.user_data is not None:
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
    query = update.callback_query
    if not query:
        return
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
    query = update.callback_query
    if not query:
        return
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greska: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        await query.edit_message_text("Ne mozete postati prosle termine.")
        return
    if update.effective_user is None or update.effective_user.id != apt.client_telegram_id:
        await query.edit_message_text("Ovo nije vas termin.")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        await query.edit_message_text(
            "Vec postoji aktivni predlog izmene za ovaj termin. Sacekajte odgovor vlasnika."
        )
        return

    if context.user_data is not None:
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
