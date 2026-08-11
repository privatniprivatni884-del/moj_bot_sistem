from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.models.child import Appointment

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


BOT_DATA_PROPOSALS_KEY = "_edit_proposals"


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    from src.handlers.edit import load_config

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def edit_select_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    owner_id = _get_owner_id(context)
    if not owner_id or update.effective_user.id != owner_id:
        await query.edit_message_text("Nemate dozvolu za ovu akciju.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        await query.edit_message_text("Ne možete menjadi prošle termine.")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        await query.edit_message_text(
            "Već postoji aktivni predlog izmene za ovaj termin. Sačekajte odgovor klijenta."
        )
        return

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
    await query.answer()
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


async def _show_what_menu(query, context, apt) -> None:
    changes = context.user_data.get("edit_changes", {})
    date_label = "\u2705 " if changes.get("date") else ""
    svc_label = "\u2705 " if changes.get("service") else ""
    emp_label = "\u2705 " if changes.get("employee") else ""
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


async def handle_client_edit_request(update, context) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        await query.edit_message_text("Ne možete menjadi prošle termine.")
        return
    if update.effective_user.id != apt.client_telegram_id:
        await query.edit_message_text("Ovo nije vaš termin.")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        await query.edit_message_text(
            "Već postoji aktivni predlog izmene za ovaj termin. Sačekajte odgovor vlasnika."
        )
        return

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
