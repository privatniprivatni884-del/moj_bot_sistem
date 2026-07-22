from __future__ import annotations

import logging
import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.config import load_config
from src.models.child import (
    Appointment,
    Employee,
    EmployeeSchedule,
    Owner,
    ScheduleOverride,
    Service,
)
from src.services.client_history import update_client_history
from src.services.feature_request import log_feature_request
from src.services.scheduler import (
    DayOverride,
    ServiceConfig,
    Slot,
    WorkingHours,
    generate_slots,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _build_service_keyboard(cfg) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(f"{s.name} — {s.duration_minutes}min" + (f" ({s.price}€)" if s.price else ""), callback_data=f"svc:{i}")]
        for i, s in enumerate(cfg.bot.services)
    ]
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _back_data(has_location: bool = False, has_employee: bool = False) -> str:
    if has_location:
        return "book_back_locations"
    if has_employee:
        return "book_back_employees"
    return "book_back_services"


def _build_date_keyboard(days_ahead: int = 14, has_employee: bool = False, has_location: bool = False) -> InlineKeyboardMarkup:
    today = date.today()
    buttons = []
    row = []
    for i in range(days_ahead):
        d = today + timedelta(days=i)
        label = d.strftime("%d.%m")
        row.append(InlineKeyboardButton(label, callback_data=f"date:{d.isoformat()}"))
        if len(row) == 4:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=_back_data(has_location, has_employee))])
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _build_slot_keyboard(slots: list[Slot], has_employee: bool = False, has_location: bool = False) -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for s in slots:
        label = s.start.strftime("%H:%M")
        row.append(InlineKeyboardButton(label, callback_data=f"slot:{s.start.isoformat()}"))
        if len(row) == 4:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=_back_data(has_location, has_employee))])
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


def _build_employee_keyboard(employees: list, is_bilo_ko: bool = True) -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(e.name, callback_data=f"emp:{e.id}")] for e in employees]
    if is_bilo_ko:
        buttons.append([InlineKeyboardButton("📋 Bilo ko", callback_data="emp:any")])
    buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data="book_back_services")])
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


async def _get_employees_for_service(sm, cfg, service_item) -> list:
    if not sm:
        return []
    from sqlalchemy import select

    from src.models.child import Employee, EmployeeService
    async with sm() as session:
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            return []
        stmt = (
            select(Employee)
            .where(Employee.owner_id == owner_obj.id)
            .where(Employee.is_active)
        )
        result = await session.execute(stmt)
        all_employees: list[Employee] = list(result.scalars().all())
        if not all_employees:
            return []
        svc_name = service_item.name
        svc_result = await session.execute(
            select(Service).where(Service.owner_id == owner_obj.id, Service.name == svc_name)
        )
        db_svc = svc_result.scalar_one_or_none()
        if not db_svc:
            return []
        es_result = await session.execute(
            select(EmployeeService.employee_id)
            .where(EmployeeService.service_id == db_svc.id)
        )
        restricted_ids = {row[0] for row in es_result.all()}
        if not restricted_ids:
            return all_employees
        return [e for e in all_employees if e.id in restricted_ids]


async def _get_employee_hours(sm, employee_id: int) -> list:
    if not sm:
        return []
    from sqlalchemy import select
    async with sm() as session:
        result = await session.execute(
            select(EmployeeSchedule).where(EmployeeSchedule.employee_id == employee_id)
        )
        rows = result.scalars().all()
        if not rows:
            return []
        return [WorkingHours(r.day_of_week, r.start_time, r.end_time) for r in rows]


def _build_location_keyboard(locations: list, has_employee: bool = False) -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(loc.name, callback_data=f"loc:{loc.name}")] for loc in locations]
    back_data = "book_back_employees" if has_employee else "book_back_services"
    buttons.append([InlineKeyboardButton("🔙 Nazad", callback_data=back_data)])
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")])
    return InlineKeyboardMarkup(buttons)


async def _get_locations_for_owner(sm, cfg) -> list:
    if not sm:
        return []
    from sqlalchemy import select

    from src.models.child import Location
    async with sm() as session:
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            return []
        result = await session.execute(
            select(Location).where(Location.owner_id == owner_obj.id, Location.is_active)
        )
        return list(result.scalars().all())


def _build_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Potvrdi", callback_data="book_confirm")],
        [InlineKeyboardButton("❌ Odustani", callback_data="book_cancel")],
    ])


def _generate_ics(slot: Slot, service_name: str, location: str) -> str:
    import zoneinfo
    tz = zoneinfo.ZoneInfo("Europe/Belgrade")
    dt_start = datetime.combine(slot.day, slot.start).replace(tzinfo=tz)
    dt_end = datetime.combine(slot.day, slot.end).replace(tzinfo=tz)
    now_utc = datetime.now(tz).astimezone(timezone.utc)
    uid = secrets.token_hex(16)
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//MojBotSistem//Termin//SR\r\n"
        "CALSCALE:GREGORIAN\r\n"
        "METHOD:PUBLISH\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"DTSTAMP:{now_utc.strftime('%Y%m%dT%H%M%SZ')}\r\n"
        f"DTSTART:{dt_start.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}\r\n"
        f"DTEND:{dt_end.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}\r\n"
        f"SUMMARY:{service_name}\r\n"
        f"LOCATION:{location or ''}\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


async def show_services_for_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not cfg.bot.services:
        text = "Trenutno nema dostupnih usluga."
        if update.callback_query:
            await update.callback_query.edit_message_text(text)
        else:
            await update.message.reply_text(text)
        return

    msg = "Izaberite uslugu:"
    if update.callback_query:
        await update.callback_query.edit_message_text(msg, reply_markup=_build_service_keyboard(cfg))
    else:
        await update.message.reply_text(msg, reply_markup=_build_service_keyboard(cfg))


async def handle_booking_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    data = query.data
    if data == "book_cancel":
        context.user_data.clear()
        await query.edit_message_text("Zakazivanje otkazano.")
        return

    if data == "book_back_services":
        await show_services_for_booking(update, context)
        return

    if data == "book_back_employees":
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        service_item = context.user_data.get("selected_service")
        if service_item:
            sm = context.bot_data.get("_sessionmaker")
            employees = await _get_employees_for_service(sm, cfg, service_item)
            if len(employees) >= 2:
                context.user_data.pop("selected_employee_id", None)
                context.user_data.pop("selected_employee_name", None)
                await query.edit_message_text(
                    "Izaberite zaposlenog:",
                    reply_markup=_build_employee_keyboard(employees),
                )
                return
        await show_services_for_booking(update, context)
        return

    if data == "book_back_locations":
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        context.user_data.pop("selected_location", None)
        sm = context.bot_data.get("_sessionmaker")
        locations = await _get_locations_for_owner(sm, cfg)
        if len(locations) >= 2:
            has_emp = context.user_data.get("selected_employee_id") is not None
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=_build_location_keyboard(locations, has_employee=has_emp),
            )
            return
        await show_services_for_booking(update, context)
        return

    if data == "book_confirm":
        await _confirm_booking(update, context)
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))

    if data.startswith("svc:"):
        idx = int(data.split(":")[1])
        context.user_data["selected_service"] = cfg.bot.services[idx]
        sm = context.bot_data.get("_sessionmaker")
        employees = await _get_employees_for_service(sm, cfg, cfg.bot.services[idx])
        if len(employees) >= 2:
            await query.edit_message_text(
                "Izaberite zaposlenog:",
                reply_markup=_build_employee_keyboard(employees),
            )
            return
        if len(employees) == 1:
            context.user_data["selected_employee_id"] = employees[0].id
            context.user_data["selected_employee_name"] = employees[0].name
        has_emp = context.user_data.get("selected_employee_id") is not None
        sm = context.bot_data.get("_sessionmaker")
        locations = await _get_locations_for_owner(sm, cfg)
        if len(locations) >= 2:
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=_build_location_keyboard(locations, has_employee=has_emp),
            )
            return
        await query.edit_message_text(
            f"Izabrali ste: {cfg.bot.services[idx].name}\n"
            f"Izaberite datum:",
            reply_markup=_build_date_keyboard(days_ahead=cfg.bot.booking_horizon_days, has_employee=has_emp),
        )
        return

    if data.startswith("emp:"):
        raw = data[4:]
        if raw == "any":
            context.user_data["selected_employee_id"] = "any"
            context.user_data["selected_employee_name"] = "Bilo ko"
        else:
            context.user_data["selected_employee_id"] = int(raw)
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        sm = context.bot_data.get("_sessionmaker")
        locations = await _get_locations_for_owner(sm, cfg)
        if len(locations) >= 2:
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=_build_location_keyboard(locations, has_employee=True),
            )
            return
        await query.edit_message_text(
            "Izaberite datum:",
            reply_markup=_build_date_keyboard(days_ahead=cfg.bot.booking_horizon_days, has_employee=True),
        )
        return

    if data.startswith("loc:"):
        loc_name = data[4:]
        context.user_data["selected_location"] = loc_name
        has_emp = context.user_data.get("selected_employee_id") is not None
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        await query.edit_message_text(
            f"Izabrali ste: {loc_name}\nIzaberite datum:",
            reply_markup=_build_date_keyboard(days_ahead=cfg.bot.booking_horizon_days, has_employee=has_emp, has_location=True),
        )
        return

    if data.startswith("date:"):
        selected_date = date.fromisoformat(data.split(":")[1])
        context.user_data["selected_date"] = selected_date
        slots = await _get_available_slots(cfg, selected_date, context)
        if not slots:
            sm = context.bot_data.get("_sessionmaker")
            if sm:
                service_name = context.user_data.get("selected_service", {}).get("name", "?")
                await log_feature_request(
                    sm,
                    cfg.bot.owner_id,
                    "booking_overflow",
                    f"Nema slobodnih termina za {selected_date.isoformat()} — usluga: {service_name}",
                )
            has_emp = context.user_data.get("selected_employee_id") is not None
            has_loc = context.user_data.get("selected_location") is not None
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            await query.edit_message_text(
                "Nema slobodnih termina za izabrani datum.\nIzaberite drugi datum:",
                reply_markup=_build_date_keyboard(days_ahead=cfg.bot.booking_horizon_days, has_employee=has_emp, has_location=has_loc),
            )
            return
        has_emp = context.user_data.get("selected_employee_id") is not None
        has_loc = context.user_data.get("selected_location") is not None
        await query.edit_message_text(
            f"Dostupni termini za {selected_date.strftime('%d.%m.%Y')}:",
            reply_markup=_build_slot_keyboard(slots, has_employee=has_emp, has_location=has_loc),
        )
        return

    if data.startswith("slot:"):
        raw = data[5:]
        parts = raw.split(":")
        slot_time = time(int(parts[0]), int(parts[1]), int(parts[2]))
        service = context.user_data["selected_service"]
        selected_date = context.user_data["selected_date"]
        total = service.duration_minutes + getattr(service, "buffer_minutes", 0)
        slot_end_dt = datetime.combine(selected_date, slot_time) + timedelta(minutes=total)
        context.user_data["selected_slot"] = Slot(selected_date, slot_time, slot_end_dt.time())
        await _show_confirmation(query, context)
        return


async def _get_available_slots(cfg, day: date, context: ContextTypes.DEFAULT_TYPE) -> list[Slot]:
    def _parse_time(t: str) -> time:
        parts = t.split(":")
        return time(int(parts[0]), int(parts[1]))
    wh = [WorkingHours(sch.day_of_week, _parse_time(sch.start_time), _parse_time(sch.end_time)) for sch in cfg.bot.schedule]
    service = context.user_data["selected_service"]
    svc_cfg = ServiceConfig(service.name, service.duration_minutes, service.price, getattr(service, "buffer_minutes", 0))
    overrides = await _get_overrides(context, day)
    emp_id = context.user_data.get("selected_employee_id")
    if emp_id and emp_id != "any":
        sm = context.bot_data.get("_sessionmaker")
        emp_hours = await _get_employee_hours(sm, emp_id) if sm else None
        existing = await _get_existing_slots(cfg, day, context, employee_id=emp_id)
        return generate_slots(day, svc_cfg, wh, existing, overrides=overrides, employee_hours=emp_hours or None)
    existing = await _get_existing_slots(cfg, day, context)
    return generate_slots(day, svc_cfg, wh, existing, overrides=overrides)


async def _get_overrides(context: ContextTypes.DEFAULT_TYPE, day: date) -> list[DayOverride]:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return []
    async with sm() as session:
        result = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == day,
            )
        )
        rows = result.scalars().all()
    return [
        DayOverride(date=ov.override_date, is_closed=ov.is_closed, start=ov.start_time, end=ov.end_time)
        for ov in rows
    ]


async def _get_existing_slots(cfg, day: date, context: ContextTypes.DEFAULT_TYPE, employee_id: int | None = None, exclude_appointment_id: int | None = None) -> list[Slot]:
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        return []
    async with sm() as session:
        stmt = (
            select(Appointment.appointment_date, Appointment.start_time, Appointment.end_time)
            .where(Appointment.appointment_date == day)
            .where(Appointment.status.in_(["confirmed", "pending"]))
        )
        if employee_id is not None:
            stmt = stmt.where(Appointment.employee_id == employee_id)
        if exclude_appointment_id is not None:
            stmt = stmt.where(Appointment.id != exclude_appointment_id)
        result = await session.execute(stmt)
        return [Slot(row.appointment_date, row.start_time, row.end_time) for row in result.all()]


async def _show_confirmation(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    service = context.user_data["selected_service"]
    slot = context.user_data["selected_slot"]
    loc_name = context.user_data.get("selected_location")
    lines = [
        "Potvrda zakazivanja:",
        "",
        f"Usluga: {service.name}",
        f"Datum: {slot.day.strftime('%d.%m.%Y')}",
        f"Vreme: {slot.start.strftime('%H:%M')} - {slot.end.strftime('%H:%M')}",
        f"Cena: {service.price}€",
    ]
    if loc_name:
        lines.append(f"Lokacija: {loc_name}")
    await query.edit_message_text("\n".join(lines), reply_markup=_build_confirm_keyboard())


async def _confirm_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    slot = context.user_data["selected_slot"]
    service_item = context.user_data["selected_service"]
    user = update.effective_user

    async with sm() as session:
        owner = await _get_owner(session, cfg.bot.owner_id)
        if not owner:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return

        db_svc = await _get_service(session, owner.id, service_item.name)
        if not db_svc:
            await query.edit_message_text("Greška: usluga nije pronađena.")
            return

        code = secrets.token_hex(16)

        emp_id = context.user_data.get("selected_employee_id")
        if emp_id == "any":
            emp_id = await _assign_any_employee(session, slot, db_svc.id, owner.id)
        if emp_id is None and context.user_data.get("selected_employee_id") is not None:
            await query.edit_message_text("Nažalost, nema dostupnih zaposlenih za izabrani termin. Izaberite drugi termin.")
            return
        selected_location = context.user_data.get("selected_location", "")
        appointment = Appointment(
            owner_id=owner.id,
            service_id=db_svc.id,
            employee_id=emp_id if isinstance(emp_id, int) else None,
            client_telegram_id=user.id if user else None,
            client_name=user.full_name if user else "",
            appointment_date=slot.day,
            start_time=slot.start,
            end_time=slot.end,
            status="confirmed",
            cancellation_code=code,
            location=selected_location,
        )
        session.add(appointment)
        await session.commit()

        await update_client_history(
            session,
            owner.id,
            user.id if user else None,
            user.full_name if user else "",
            "",
            service_item.price,
        )
        await session.commit()

    lines = [
        "✅ Termin uspešno zakazan!",
        "",
        f"Usluga: {service_item.name}",
        f"Datum: {slot.day.strftime('%d.%m.%Y')}",
        f"Vreme: {slot.start.strftime('%H:%M')} - {slot.end.strftime('%H:%M')}",
        f"Cena: {service_item.price}€",
        "",
        f"Šifra za otkazivanje: {code}",
    ]
    await query.edit_message_text("\n".join(lines))

    loc_name = context.user_data.get("selected_location", "")
    ics_location = loc_name or cfg.bot.location
    ics_content = _generate_ics(slot, service_item.name, ics_location)
    await context.bot.send_document(
        chat_id=update.effective_chat.id,
        document=InputFile(ics_content.encode("utf-8"), filename="termin.ics"),
        caption="Dodajte termin u svoj kalendar.",
    )

    context.user_data.clear()


async def _get_owner(session: AsyncSession, owner_telegram_id: int) -> Owner | None:
    result = await session.execute(
        select(Owner).where(Owner.telegram_id == owner_telegram_id)
    )
    return result.scalar_one_or_none()


async def _assign_any_employee(session: AsyncSession, slot: Slot, service_id: int, owner_id: int) -> int | None:
    from sqlalchemy import select

    from src.models.child import Employee
    result = await session.execute(
        select(Employee).where(Employee.owner_id == owner_id, Employee.is_active)
    )
    employees: list[Employee] = list(result.scalars().all())
    for emp in employees:
        cnt = await session.execute(
            select(Appointment).where(
                Appointment.employee_id == emp.id,
                Appointment.appointment_date == slot.day,
                Appointment.start_time < slot.end,
                Appointment.end_time > slot.start,
                Appointment.status.in_(["confirmed", "pending"]),
            )
        )
        if cnt.first() is None:
            return emp.id
    return None


async def _get_service(session: AsyncSession, owner_id: int, name: str) -> Service | None:
    result = await session.execute(
        select(Service).where(Service.owner_id == owner_id, Service.name == name)
    )
    return result.scalar_one_or_none()


booking_callback_handler = CallbackQueryHandler(
    handle_booking_callback,
    pattern=r"^(svc:\d+|date:\d{4}-\d{2}-\d{2}|slot:\d{2}:\d{2}:\d{2}|emp:\d+|emp:any|loc:[^|]+|book_cancel|book_back_services|book_back_employees|book_back_locations|book_confirm)$",
)
