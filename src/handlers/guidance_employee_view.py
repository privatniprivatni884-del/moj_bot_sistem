from __future__ import annotations

from typing import Any, Coroutine

from sqlalchemy import select
from telegram import Message, Update
from telegram.ext import ContextTypes

from src.models.child import (
    Appointment,
    Employee,
    EmployeeSchedule,
    EmployeeService,
    Service,
)

DAY_NAMES_REVERSE = {0: "pon", 1: "uto", 2: "sre", 3: "čet", 4: "pet", 5: "sub", 6: "ned"}


async def show_employee_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        rows = await session.execute(
            select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp_obj.id)
        )
        entries = rows.scalars().all()
    if not entries:
        await update.message.reply_text(
            f"Raspored za {emp_obj.name}:\nNema definisanog rasporeda — koristi se globalni."
        )
        return
    lines = [f"Raspored za {emp_obj.name}:"]
    for e in entries:
        day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
        s = (
            e.start_time.strftime("%H:%M")
            if hasattr(e.start_time, "strftime")
            else str(e.start_time)
        )
        es = e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
        lines.append(f"  {day_name}: {s} — {es}")
    await update.message.reply_text("\n".join(lines))


async def show_employee_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from datetime import date

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        result = await session.execute(
            select(Appointment)
            .where(
                Appointment.employee_id == emp_obj.id,
                Appointment.status == "confirmed",
                Appointment.appointment_date >= date.today(),
            )
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await update.message.reply_text("Nemate predstojećih termina.")
        return
    lines = ["📅 Vaši termini:", ""]
    for a in apts:
        lines.append(
            f"• {a.appointment_date.strftime('%d.%m.%Y')} "
            f"{a.start_time.strftime('%H:%M')} — {a.client_name}"
        )
    await update.message.reply_text("\n".join(lines))


async def show_employee_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    def _reply(text: str) -> Coroutine[Any, Any, Message | None]:
        if update.callback_query:
            return update.callback_query.edit_message_text(text)
        return update.message.reply_text(text)

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await _reply("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await _reply("Niste prepoznati kao zaposleni.")
            return
        emp_name = emp_obj.name
        result = await session.execute(
            select(Service)
            .join(EmployeeService, EmployeeService.service_id == Service.id)
            .where(EmployeeService.employee_id == emp_obj.id, Service.is_active)
            .order_by(Service.name)
        )
        services = result.scalars().all()
    if not services:
        await _reply(
            f"Vaše usluge:\n{emp_name} — trenutno nemate definisane usluge."
        )
        return
    lines = [f"Vaše usluge ({emp_name}):"]
    for s in services:
        lines.append(f"  • {s.name} — {s.duration_minutes}min")
    await _reply("\n".join(lines))
