from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Coroutine

from sqlalchemy import select
from telegram import InlineKeyboardMarkup, Message, Update
from telegram.ext import ContextTypes

from src.models.child import (
    Appointment,
    Employee,
    EmployeeSchedule,
    EmployeeService,
    Owner,
    Service,
)

DAY_NAMES_REVERSE = {0: "pon", 1: "uto", 2: "sre", 3: "čet", 4: "pet", 5: "sub", 6: "ned"}

EDIT_PROFILE_ENABLED = False


async def handle_edit_profile(update, context) -> None:
    query = update.callback_query
    await query.answer("Izmena profila dolazi uskoro.")


def _close_markup() -> InlineKeyboardMarkup:
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    from src.bot.child.ui_labels import close_markup

    rows = []
    if EDIT_PROFILE_ENABLED:
        rows.append([InlineKeyboardButton("✏️ Izmeni profil", callback_data="edit_profile")])
    rows.extend(list(row) for row in close_markup().inline_keyboard)
    return InlineKeyboardMarkup(rows)


@dataclass
class _WorkerIdentity:
    id: int
    name: str
    is_owner_as_worker: bool


async def _resolve_worker_identity(update, context, session):
    result = await session.execute(
        select(Employee).where(
            Employee.telegram_id == update.effective_user.id, Employee.is_active
        )
    )
    emp = result.scalars().first()
    if emp:
        return _WorkerIdentity(id=emp.id, name=emp.name, is_owner_as_worker=False)
    bot_data = context.bot_data
    if not isinstance(bot_data, dict):
        return None
    if (
        update.effective_user.id == bot_data.get("_owner_id")
        and bool(bot_data.get("_owner_is_worker", False))
        and bot_data.get("_owner_db_id")
    ):
        owner = await session.execute(
            select(Owner).where(Owner.id == bot_data["_owner_db_id"])
        )
        owner_obj = owner.scalar_one_or_none()
        if owner_obj:
            return _WorkerIdentity(
                id=owner_obj.id,
                name=owner_obj.name or owner_obj.business_name or "Vlasnik",
                is_owner_as_worker=True,
            )
    return None


async def _load_worker_services(session, worker) -> list[Service]:
    if worker.is_owner_as_worker:
        result = await session.execute(
            select(Service)
            .where(Service.owner_id == worker.id, Service.is_active)
            .order_by(Service.name)
        )
    else:
        result = await session.execute(
            select(Service)
            .join(EmployeeService, EmployeeService.service_id == Service.id)
            .where(EmployeeService.employee_id == worker.id, Service.is_active)
            .order_by(Service.name)
        )
    return result.scalars().all()


async def _load_worker_schedule(session, worker) -> list[EmployeeSchedule]:
    if worker.is_owner_as_worker:
        return []
    result = await session.execute(
        select(EmployeeSchedule).where(EmployeeSchedule.employee_id == worker.id)
    )
    return result.scalars().all()


async def show_employee_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        worker = await _resolve_worker_identity(update, context, session)
        if not worker:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        entries = await _load_worker_schedule(session, worker)
    if not entries:
        await update.message.reply_text(
            f"Raspored za {worker.name}:\nNema definisanog rasporeda — koristi se globalni.",
            reply_markup=_close_markup(),
        )
        return
    lines = [f"Raspored za {worker.name}:"]
    for e in entries:
        day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
        s = (
            e.start_time.strftime("%H:%M")
            if hasattr(e.start_time, "strftime")
            else str(e.start_time)
        )
        es = e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
        lines.append(f"  {day_name}: {s} — {es}")
    await update.message.reply_text("\n".join(lines), reply_markup=_close_markup())


async def show_employee_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    def _reply(
        text: str, reply_markup: InlineKeyboardMarkup | None = None
    ) -> Coroutine[Any, Any, Message | bool | None]:
        if update.callback_query:
            return update.callback_query.edit_message_text(text, reply_markup=reply_markup)
        if update.message:
            return update.message.reply_text(text, reply_markup=reply_markup)
        # Return a no-op coroutine
        async def _noop() -> None:
            pass
        return _noop()

    from datetime import date, timedelta

    today = date.today()
    tomorrow = today + timedelta(days=1)
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await _reply("Baza nije dostupna.")
        return
    async with sm() as session:
        worker = await _resolve_worker_identity(update, context, session)
        if not worker:
            await _reply("Niste prepoznati kao zaposleni.")
            return
        worker_scope = (
            Appointment.owner_id == worker.id
            if worker.is_owner_as_worker
            else Appointment.employee_id == worker.id
        )
        result = await session.execute(
            select(Appointment)
            .where(
                worker_scope,
                Appointment.status == "confirmed",
                Appointment.appointment_date >= today,
            )
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await _reply("Nemate predstojećih termina.", reply_markup=_close_markup())
        return
    lines = ["📅 Vaši termini:", ""]
    current_label = None
    for a in apts:
        date_str = a.appointment_date.strftime("%d.%m.%Y")
        if a.appointment_date == today:
            label = "📅 Danas"
        elif a.appointment_date == tomorrow:
            label = "📅 Sutra"
        else:
            label = f"🗓 {date_str}"
        if label != current_label:
            if a.appointment_date in (today, tomorrow):
                lines.append(f"{label} ({date_str}):")
            else:
                lines.append(f"{label}:")
            current_label = label
        lines.append(f"  • {a.start_time.strftime('%H:%M')} — {a.client_name}")
    await _reply("\n".join(lines), reply_markup=_close_markup())


async def show_employee_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        worker = await _resolve_worker_identity(update, context, session)
        if not worker:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        lines = [f"🧑‍🔧 Profil: {worker.name}", ""]
        if worker.is_owner_as_worker:
            lines.append("👑 Vlasnik (radnički mod)")
        if update.effective_user:
            lines.append(f"👤 Telegram ID: {update.effective_user.id}")
        lines.append("")
        services = await _load_worker_services(session, worker)
        lines.append("🛠 Usluge:")
        if services:
            for s in services:
                lines.append(f"  • {s.name} — {s.duration_minutes}min")
        else:
            lines.append("  (nema definisanih usluga)")
        lines.append("")
        entries = await _load_worker_schedule(session, worker)
        lines.append("🗓 Raspored:")
        if entries:
            for e in entries:
                day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
                start_str = e.start_time.strftime("%H:%M") if hasattr(e.start_time, "strftime") else str(e.start_time)
                end_str = e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
                lines.append(f"  {day_name}: {start_str} — {end_str}")
        else:
            lines.append("  (koristi se globalni raspored)")
    await update.message.reply_text("\n".join(lines), reply_markup=_close_markup())


async def show_employee_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    def _reply(
        text: str, reply_markup: InlineKeyboardMarkup | None = None
    ) -> Coroutine[Any, Any, Message | bool | None]:
        if update.callback_query:
            return update.callback_query.edit_message_text(text, reply_markup=reply_markup)
        if update.message:
            return update.message.reply_text(text, reply_markup=reply_markup)
        # Return a no-op coroutine
        async def _noop() -> None:
            pass
        return _noop()

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await _reply("Baza nije dostupna.")
        return
    async with sm() as session:
        worker = await _resolve_worker_identity(update, context, session)
        if not worker:
            await _reply("Niste prepoznati kao zaposleni.")
            return
        emp_name = worker.name
        services = await _load_worker_services(session, worker)
    if not services:
        await _reply(
            f"Vaše usluge:\n{emp_name} — trenutno nemate definisane usluge.",
            reply_markup=_close_markup(),
        )
        return
    lines = [f"Vaše usluge ({emp_name}):"]
    for s in services:
        lines.append(f"  • {s.name} — {s.duration_minutes}min")
    await _reply("\n".join(lines), reply_markup=_close_markup())
