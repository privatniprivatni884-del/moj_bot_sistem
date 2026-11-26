from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Message, Update
from telegram.ext import ContextTypes

from src.models.child import Appointment, EmployeeService
from src.services.notifications import record_undelivered

from .shared import BOT_DATA_PROPOSALS_KEY

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def _record_undelivered_owner(context: ContextTypes.DEFAULT_TYPE, text: str) -> None:
    sm = context.bot_data.get("_sessionmaker")
    owner_db_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_db_id:
        return
    try:
        await record_undelivered(
            sm,
            owner_db_id,
            context.bot_data.get("_bot_id", "config"),
            text,
        )
    except Exception:
        logger.exception("Failed to record undelivered owner message")


async def _validate_and_apply(
    session: AsyncSession, apt: Appointment, proposal: dict, context: ContextTypes.DEFAULT_TYPE
) -> str | None:
    if proposal["changes"].get("service") and proposal["changes"].get("employee"):
        new_svc_id = proposal["new_service_id"]
        new_emp_id = proposal["new_employee_id"]
        emp_svc_result = await session.execute(
            select(EmployeeService).where(
                EmployeeService.employee_id == new_emp_id,
                EmployeeService.service_id == new_svc_id,
            )
        )
        all_emp_svc = await session.execute(
            select(EmployeeService).where(EmployeeService.employee_id == new_emp_id)
        )
        if all_emp_svc.scalars().all() and not emp_svc_result.scalar_one_or_none():
            return (
                "Izabrani zaposleni ne pruža izabranu uslugu. "
                "Molimo kontaktirajte salon za dogovor."
            )

    if proposal["changes"].get("date"):
        new_date = proposal["new_date"] or apt.appointment_date
        from src.handlers.booking import _get_existing_slots
        from src.handlers.edit import load_config

        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        existing = await _get_existing_slots(
            cfg, new_date, context, exclude_appointment_id=apt.id
        )
        new_start = proposal["new_start_time"] or apt.start_time
        new_end = proposal["new_end_time"] or apt.end_time
        for slot in existing:
            if slot.start == new_start and slot.end == new_end:
                return (
                    "Nažalost, termin je već zauzet. "
                    "Molimo vas da kontaktirate salon za dogovor oko novog termina."
                )

    if proposal["changes"].get("date"):
        apt.appointment_date = proposal["new_date"] or apt.appointment_date
        apt.start_time = proposal["new_start_time"] or apt.start_time
        apt.end_time = proposal["new_end_time"] or apt.end_time
        apt.reminder_sent_24h = False
        apt.reminder_sent_2h = False
    if proposal["changes"].get("service") and proposal["new_service_id"]:
        apt.service_id = proposal["new_service_id"]
    if proposal["changes"].get("employee") and proposal["new_employee_id"]:
        apt.employee_id = proposal["new_employee_id"]
    return None


async def client_accept_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        if isinstance(query.message, Message):
            await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        if isinstance(query.message, Message):
            await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt or apt.status != "confirmed":
            if isinstance(query.message, Message):
                await query.edit_message_text("Termin više nije dostupan.")
            proposals.pop(appt_id, None)
            return

        if apt.appointment_date < date.today():
            if isinstance(query.message, Message):
                await query.edit_message_text("Nažalost, termin je već prošao.")
            proposals.pop(appt_id, None)
            return

        error = await _validate_and_apply(session, apt, proposal, context)
        if error:
            if isinstance(query.message, Message):
                await query.edit_message_text(error)
            proposals.pop(appt_id, None)
            return

        await session.commit()

        if isinstance(query.message, Message):
            await query.edit_message_text("✅ Izmena termina prihvaćena. Vaš termin je ažuriran.")

        try:
            await context.bot.send_message(
                chat_id=proposal["owner_telegram_id"],
                text=f"✅ Klijent je prihvatio izmenu termina #{appt_id}.",
            )
        except Exception:
            logger.exception("Failed to notify owner about accepted edit")
            await _record_undelivered_owner(
                context, f"✅ Klijent je prihvatio izmenu termina #{appt_id}."
            )

    proposals.pop(appt_id, None)


async def owner_accept_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        if isinstance(query.message, Message):
            await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    if not update.effective_user or update.effective_user.id != proposal["owner_telegram_id"]:
        if isinstance(query.message, Message):
            await query.edit_message_text("Nedovoljne privilegije.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        if isinstance(query.message, Message):
            await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt or apt.status != "confirmed":
            if isinstance(query.message, Message):
                await query.edit_message_text("Termin više nije dostupan.")
            proposals.pop(appt_id, None)
            return

        if apt.appointment_date < date.today():
            if isinstance(query.message, Message):
                await query.edit_message_text("Nažalost, termin je već prošao.")
            proposals.pop(appt_id, None)
            return

        error = await _validate_and_apply(session, apt, proposal, context)
        if error:
            if isinstance(query.message, Message):
                await query.edit_message_text(error)
            proposals.pop(appt_id, None)
            return

        await session.commit()

        if isinstance(query.message, Message):
            await query.edit_message_text("✅ Zahtev klijenta prihvaćen. Termin je ažuriran.")

        try:
            await context.bot.send_message(
                chat_id=proposal["client_telegram_id"],
                text=f"✅ Vaš zahtev za izmenu termina #{appt_id} je prihvaćen.",
            )
        except Exception:
            logger.exception("Failed to notify client about accepted edit request")

    proposals.pop(appt_id, None)


async def owner_reject_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        if isinstance(query.message, Message):
            await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    if not update.effective_user or update.effective_user.id != proposal["owner_telegram_id"]:
        if isinstance(query.message, Message):
            await query.edit_message_text("Nedovoljne privilegije.")
        return

    if isinstance(query.message, Message):
        await query.edit_message_text("❌ Zahtev klijenta odbijen. Termin ostaje nepromenjen.")

    try:
        await context.bot.send_message(
            chat_id=proposal["client_telegram_id"],
            text=f"❌ Vlasnik je odbio zahtev za izmenu termina #{appt_id}. Termin ostaje nepromenjen.",
        )
    except Exception:
        logger.exception("Failed to notify client about rejected edit request")

    proposals.pop(appt_id, None)


async def client_reject_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        if isinstance(query.message, Message):
            await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        if isinstance(query.message, Message):
            await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if apt and apt.status == "confirmed":
            apt.status = "cancelled"
            await session.commit()

        await query.edit_message_text("❌ Vaš termin je otkazan po vašem zahtevu.")

        try:
            await context.bot.send_message(
                chat_id=proposal["owner_telegram_id"],
                text=f"❌ Klijent je otkazao termin #{appt_id} nakon predloga izmene.",
            )
        except Exception:
            logger.exception("Failed to notify owner about rejected edit")
            await _record_undelivered_owner(
                context, f"❌ Klijent je otkazao termin #{appt_id} nakon predloga izmene."
            )

    proposals.pop(appt_id, None)
