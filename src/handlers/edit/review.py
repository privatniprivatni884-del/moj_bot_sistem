from __future__ import annotations

import logging

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.models.child import Appointment, Employee, Service

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


def _review_keyboard(appt_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    _label("send_proposal"), callback_data=f"edit_submit:{appt_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    _label("back"), callback_data=f"edit_what:{appt_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    _label("cancel_action"), callback_data=f"edit_cancel:{appt_id}"
                )
            ],
        ]
    )


async def edit_done_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not context.user_data:
        return
    changes = context.user_data.get("edit_changes", {})
    if not changes:
        if query.message:
            await query.edit_message_text("Niste uneli nijednu izmenu.")
        return
    if query.message:
        await query.edit_message_text(
            "Unesite razlog izmene (obavezno):",
        )
    if context.user_data:
        context.user_data["edit_awaiting_reason"] = True


async def edit_reason_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data or not context.user_data.get("edit_awaiting_reason"):
        return
    if not update.message or not update.message.text:
        return
    from telegram.ext import ApplicationHandlerStop

    reason = update.message.text.strip()
    if not reason:
        await update.message.reply_text(
            "Razlog ne mo\u017ee biti prazan. Molimo unesite razlog izmene:"
        )
        raise ApplicationHandlerStop
    if context.user_data:
        context.user_data["edit_reason"] = reason
        context.user_data["edit_awaiting_reason"] = False
    appt_id = context.user_data.get("edit_appointment_id") if context.user_data else None
    changes = context.user_data.get("edit_changes", {}) if context.user_data else {}
    if not appt_id:
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        if update.message:
            await update.message.reply_text("Gre\u0161ka: baza podataka nije dostupna.")
        raise ApplicationHandlerStop
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            if update.message:
                await update.message.reply_text("Termin nije prona\u0111en.")
            raise ApplicationHandlerStop
        svc_result = await session.execute(select(Service).where(Service.id == apt.service_id))
        current_svc = svc_result.scalar_one_or_none()
        new_svc_name = ""
        if changes.get("service") and context.user_data and context.user_data.get("edit_new_service_id"):
            new_svc_result = await session.execute(
                select(Service).where(Service.id == context.user_data["edit_new_service_id"])
            )
            new_svc = new_svc_result.scalar_one_or_none()
            new_svc_name = new_svc.name if new_svc else ""

        lines = [
            "\U0001f4cb Pregled izmene:",
            "",
            f"\U0001f7e2 Staro: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
        ]
        if current_svc:
            lines.append(f"   Usluga: {current_svc.name}")
        if changes.get("date"):
            new_d = context.user_data.get("edit_new_date") if context.user_data else apt.appointment_date
            if not new_d:
                new_d = apt.appointment_date
            new_st = context.user_data.get("edit_new_start_time") if context.user_data else apt.start_time
            if not new_st:
                new_st = apt.start_time
            new_et = context.user_data.get("edit_new_end_time") if context.user_data else apt.end_time
            if not new_et:
                new_et = apt.end_time
            lines.append(
                f"\U0001f195 Novo vreme: {new_d.strftime('%d.%m.%Y')} {new_st.strftime('%H:%M')} - {new_et.strftime('%H:%M')}"
            )
        if changes.get("service") and new_svc_name:
            lines.append(f"\U0001f195 Usluga: {new_svc_name}")
        if changes.get("employee"):
            emp_result = await session.execute(
                select(Employee).where(Employee.id == context.user_data.get("edit_new_employee_id")) if context.user_data else select(Employee).where(Employee.id == -1)
            )
            new_emp = emp_result.scalar_one_or_none()
            if new_emp:
                lines.append(f"\U0001f195 Zaposleni: {new_emp.name}")
        lines.append(f"\nRazlog: {reason}")
        if context.user_data and context.user_data.get("edit_initiator", "owner") == "client":
            lines.append("\nPo\u0161alji zahtev vlasniku?")
        else:
            lines.append("\nPo\u0161alji predlog klijentu?")

    kb = _review_keyboard(appt_id)
    if update.message:
        await update.message.reply_text("\n".join(lines), reply_markup=kb)
    raise ApplicationHandlerStop
