from __future__ import annotations

import logging

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.models.child import Appointment, Employee, Service

from .shared import BOT_DATA_PROPOSALS_KEY

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


def _clear_edit_state(user_data: dict) -> None:
    for key in list(user_data):
        if key.startswith("edit_"):
            del user_data[key]


async def edit_submit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    appt_id = int(query.data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        if query.message:
            await query.edit_message_text("Gre\u0161ka: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            if query.message:
                await query.edit_message_text("Termin nije prona\u0111en.")
            return

        from src.handlers.edit import load_config

        proposal = {
            "appointment_id": appt_id,
            "owner_id": apt.owner_id,
            "owner_telegram_id": load_config(
                context.bot_data.get("_bot_id", "config")
            ).bot.owner_id,
            "client_telegram_id": apt.client_telegram_id,
            "initiator": context.user_data.get("edit_initiator", "owner") if context.user_data else "owner",
            "changes": dict(context.user_data.get("edit_changes", {})) if context.user_data else {},
            "new_date": context.user_data.get("edit_new_date") if context.user_data else None,
            "new_start_time": context.user_data.get("edit_new_start_time") if context.user_data else None,
            "new_end_time": context.user_data.get("edit_new_end_time") if context.user_data else None,
            "new_service_id": context.user_data.get("edit_new_service_id") if context.user_data else None,
            "new_employee_id": context.user_data.get("edit_new_employee_id") if context.user_data else None,
            "reason": context.user_data.get("edit_reason", "") if context.user_data else "",
            "old_service_id": apt.service_id,
            "old_employee_id": apt.employee_id,
            "old_date": apt.appointment_date,
            "old_start_time": apt.start_time,
            "old_end_time": apt.end_time,
        }

        proposals = context.bot_data.setdefault(BOT_DATA_PROPOSALS_KEY, {})
        proposals[appt_id] = proposal

        old_lines = [
            "\U0001f4dd Predlog izmene termina",
            "Salon predla\u017ee promenu va\u0161eg termina:",
            "",
            f"\U0001f7e2 Staro: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
        ]
        new_lines = []
        if proposal["changes"].get("date"):
            nd = proposal["new_date"] or apt.appointment_date
            ns = proposal["new_start_time"] or apt.start_time
            ne = proposal["new_end_time"] or apt.end_time
            new_lines.append(
                f"   Vreme: {nd.strftime('%d.%m.%Y')} {ns.strftime('%H:%M')} - {ne.strftime('%H:%M')}"
            )
        if proposal["changes"].get("service") and proposal["new_service_id"]:
            svc_result = await session.execute(
                select(Service).where(Service.id == proposal["new_service_id"])
            )
            svc = svc_result.scalar_one_or_none()
            if svc:
                new_lines.append(f"   Usluga: {svc.name}")
        if proposal["changes"].get("employee") and proposal["new_employee_id"]:
            emp_result = await session.execute(
                select(Employee).where(Employee.id == proposal["new_employee_id"])
            )
            emp = emp_result.scalar_one_or_none()
            if emp:
                new_lines.append(f"   Zaposleni: {emp.name}")
        new_lines.append(f"\nRazlog: {proposal['reason']}")

        if proposal["initiator"] == "client":
            old_lines = [
                "\U0001f4dd Zahtev klijenta za izmenu termina",
                "Klijent tra\u017ei promenu svog termina:",
                "",
                f"\U0001f7e2 Staro: {proposal['old_date'].strftime('%d.%m.%Y')} {proposal['old_start_time'].strftime('%H:%M')} - {proposal['old_end_time'].strftime('%H:%M')}",
            ]
            if proposal["old_service_id"]:
                old_svc_result = await session.execute(
                    select(Service).where(Service.id == proposal["old_service_id"])
                )
                old_svc = old_svc_result.scalar_one_or_none()
                if old_svc:
                    old_lines.append(f"   Usluga: {old_svc.name}")
            text = "\n".join(old_lines + ["\U0001f195 Novo:"] + new_lines)
            kb = [
                [
                    InlineKeyboardButton(
                        _label("accept"), callback_data=f"owner_edit_accept:{appt_id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        _label("reject"), callback_data=f"owner_edit_reject:{appt_id}"
                    )
                ],
            ]
            recipient_id = proposal["owner_telegram_id"]
            confirm_msg = "\u2705 Zahtev za izmenu poslat vlasniku."
            fail_msg = (
                "Gre\u0161ka: nije mogu\u0107e poslati zahtev vlasniku. Izmena poni\u0161tena."
            )
        else:
            text = "\n".join(
                old_lines
                + ["\U0001f195 Novo:"]
                + new_lines
                + ["", "[\u2705 Prihvati] ili [\u274c Otka\u017ei termin]"]
            )
            kb = [
                [
                    InlineKeyboardButton(
                        _label("accept"), callback_data=f"client_edit_accept:{appt_id}"
                    )
                ],
                [
                    InlineKeyboardButton(
                        _label("cancel"), callback_data=f"client_edit_reject:{appt_id}"
                    )
                ],
            ]
            recipient_id = apt.client_telegram_id
            confirm_msg = "\u2705 Predlog izmene poslat klijentu."
            fail_msg = (
                "Gre\u0161ka: nije mogu\u0107e poslati obave\u0161tenje klijentu. Izmena poni\u0161tena."
            )

        try:
            await context.bot.send_message(
                chat_id=recipient_id,
                text=text,
                reply_markup=InlineKeyboardMarkup(kb),
            )
            if query.message:
                await query.edit_message_text(confirm_msg)
            if context.user_data:
                _clear_edit_state(context.user_data)
        except Exception:
            logger.exception("Failed to send edit notification")
            proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
            proposals.pop(appt_id, None)
            if query.message:
                await query.edit_message_text(fail_msg)


async def edit_cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if context.user_data:
        _clear_edit_state(context.user_data)
    if query.message:
        await query.edit_message_text("Izmena termina otkazana.")
