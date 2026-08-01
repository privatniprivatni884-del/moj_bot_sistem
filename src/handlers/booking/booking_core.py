from __future__ import annotations

import logging
import secrets
from datetime import date, datetime, time, timedelta, timezone
from typing import TYPE_CHECKING

from telegram import InputFile, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from sqlalchemy import select

import src.handlers.booking as _booking
from src.models.child import Appointment, Employee
from src.services.registry_client import send_event_to_father
from src.services.scheduler import Slot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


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


async def show_services_for_booking(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
    if not cfg.bot.services:
        text = "Trenutno nema dostupnih usluga."
        if update.callback_query:
            await update.callback_query.edit_message_text(text)
        else:
            await update.message.reply_text(text)
        return

    msg = "Izaberite uslugu:"
    if update.callback_query:
        await update.callback_query.edit_message_text(
            msg, reply_markup=_booking._build_service_keyboard(cfg)
        )
    else:
        await update.message.reply_text(msg, reply_markup=_booking._build_service_keyboard(cfg))


async def handle_booking_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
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
        cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
        service_item = context.user_data.get("selected_service")
        if service_item:
            sm = context.bot_data.get("_sessionmaker")
            employees = await _booking._get_employees_for_service(sm, cfg, service_item)
            if len(employees) >= 2:
                context.user_data.pop("selected_employee_id", None)
                context.user_data.pop("selected_employee_name", None)
                await query.edit_message_text(
                    "Izaberite zaposlenog:",
                    reply_markup=_booking._build_employee_keyboard(employees),
                )
                return
        await show_services_for_booking(update, context)
        return

    if data == "book_back_locations":
        cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
        context.user_data.pop("selected_location", None)
        sm = context.bot_data.get("_sessionmaker")
        locations = await _booking._get_locations_for_owner(sm, cfg)
        if len(locations) >= 2:
            has_emp = context.user_data.get("selected_employee_id") is not None
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=_booking._build_location_keyboard(locations, has_employee=has_emp),
            )
            return
        await show_services_for_booking(update, context)
        return

    if data == "book_confirm":
        await _booking._confirm_booking(update, context)
        return

    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))

    if data.startswith("svc:"):
        idx = int(data.split(":")[1])
        context.user_data["selected_service"] = cfg.bot.services[idx]
        sm = context.bot_data.get("_sessionmaker")
        employees = await _booking._get_employees_for_service(
            sm, cfg, cfg.bot.services[idx]
        )
        if len(employees) >= 2:
            await query.edit_message_text(
                "Izaberite zaposlenog:",
                reply_markup=_booking._build_employee_keyboard(employees),
            )
            return
        if len(employees) == 1:
            context.user_data["selected_employee_id"] = employees[0].id
            context.user_data["selected_employee_name"] = employees[0].name
        has_emp = context.user_data.get("selected_employee_id") is not None
        sm = context.bot_data.get("_sessionmaker")
        locations = await _booking._get_locations_for_owner(sm, cfg)
        if len(locations) >= 2:
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=_booking._build_location_keyboard(locations, has_employee=has_emp),
            )
            return
        await query.edit_message_text(
            f"Izabrali ste: {cfg.bot.services[idx].name}\nIzaberite datum:",
            reply_markup=_booking._build_date_keyboard(
                days_ahead=cfg.bot.booking_horizon_days, has_employee=has_emp
            ),
        )
        return

    if data.startswith("emp:"):
        raw = data[4:]
        if raw == "any":
            context.user_data["selected_employee_id"] = "any"
            context.user_data["selected_employee_name"] = "Bilo ko"
        else:
            context.user_data["selected_employee_id"] = int(raw)
        cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
        sm = context.bot_data.get("_sessionmaker")
        locations = await _booking._get_locations_for_owner(sm, cfg)
        if len(locations) >= 2:
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=_booking._build_location_keyboard(locations, has_employee=True),
            )
            return
        await query.edit_message_text(
            "Izaberite datum:",
            reply_markup=_booking._build_date_keyboard(
                days_ahead=cfg.bot.booking_horizon_days, has_employee=True
            ),
        )
        return

    if data.startswith("loc:"):
        loc_name = data[4:]
        context.user_data["selected_location"] = loc_name
        has_emp = context.user_data.get("selected_employee_id") is not None
        cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
        await query.edit_message_text(
            f"Izabrali ste: {loc_name}\nIzaberite datum:",
            reply_markup=_booking._build_date_keyboard(
                days_ahead=cfg.bot.booking_horizon_days,
                has_employee=has_emp,
                has_location=True,
            ),
        )
        return

    if data.startswith("date:"):
        selected_date = date.fromisoformat(data.split(":")[1])
        context.user_data["selected_date"] = selected_date
        slots = await _booking._get_available_slots(cfg, selected_date, context)
        if not slots:
            sm = context.bot_data.get("_sessionmaker")
            if sm:
                service_name = context.user_data.get("selected_service", {}).get("name", "?")
                await _booking.log_feature_request(
                    sm,
                    cfg.bot.owner_id,
                    "booking_overflow",
                    f"Nema slobodnih termina za {selected_date.isoformat()} — usluga: {service_name}",
                )
            has_emp = context.user_data.get("selected_employee_id") is not None
            has_loc = context.user_data.get("selected_location") is not None
            cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
            await query.edit_message_text(
                "Nema slobodnih termina za izabrani datum.\nIzaberite drugi datum:",
                reply_markup=_booking._build_date_keyboard(
                    days_ahead=cfg.bot.booking_horizon_days,
                    has_employee=has_emp,
                    has_location=has_loc,
                ),
            )
            return
        has_emp = context.user_data.get("selected_employee_id") is not None
        has_loc = context.user_data.get("selected_location") is not None
        await query.edit_message_text(
            f"Dostupni termini za {selected_date.strftime('%d.%m.%Y')}:",
            reply_markup=_booking._build_slot_keyboard(
                slots, has_employee=has_emp, has_location=has_loc
            ),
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
        context.user_data["selected_slot"] = Slot(
            selected_date, slot_time, slot_end_dt.time()
        )
        await _show_confirmation(query, context)
        return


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
    await query.edit_message_text(
        "\n".join(lines), reply_markup=_booking._build_confirm_keyboard()
    )


async def _confirm_booking(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
    slot = context.user_data["selected_slot"]
    service_item = context.user_data["selected_service"]
    user = update.effective_user

    emp_telegram_id = None
    emp_obj = None

    async with sm() as session:
        owner = await _booking._get_owner(session, cfg.bot.owner_id)
        if not owner:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return

        db_svc = await _booking._get_service(session, owner.id, service_item.name)
        if not db_svc:
            await query.edit_message_text("Greška: usluga nije pronađena.")
            return

        code = secrets.token_hex(16)

        emp_id = context.user_data.get("selected_employee_id")
        if emp_id == "any":
            emp_id = await _booking._assign_any_employee(
                session, slot, db_svc.id, owner.id
            )
        if emp_id is None and context.user_data.get("selected_employee_id") is not None:
            await query.edit_message_text(
                "Nažalost, nema dostupnih zaposlenih za izabrani termin. Izaberite drugi termin."
            )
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

        if isinstance(emp_id, int):
            emp_result = await session.execute(
                select(Employee).where(Employee.id == emp_id)
            )
            emp_obj = emp_result.scalar_one_or_none()
            if emp_obj:
                emp_telegram_id = emp_obj.telegram_id

        await _booking.update_client_history(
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

    client_name = user.full_name if user else ""
    notif = (
        f"📅 Novi termin:\n"
        f"{service_item.name} — {slot.day.strftime('%d.%m.%Y')} "
        f"{slot.start.strftime('%H:%M')}\n"
        f"Klijent: {client_name}"
    )
    recipients = set()
    if emp_telegram_id:
        recipients.add(emp_telegram_id)
    recipients.add(cfg.bot.owner_id)
    if isinstance(emp_id, int) and not emp_telegram_id:
        logger.warning(
            "Appointment %s: assigned employee %s has no telegram_id; owner still notified",
            appointment.id,
            emp_id,
        )
    for tg in recipients:
        try:
            await context.bot.send_message(chat_id=tg, text=notif)
        except Exception as exc:
            logger.warning("Failed to notify %s: %s", tg, exc)

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "appointment_booked",
        {
            "service": service_item.name,
            "date": slot.day.isoformat(),
            "time": slot.start.strftime("%H:%M"),
            "employee_name": emp_obj.name if isinstance(emp_id, int) and emp_obj else None,
            "client_name": client_name,
        },
    )

    context.user_data.clear()


booking_callback_handler = CallbackQueryHandler(
    handle_booking_callback,
    pattern=r"^(svc:\d+|date:\d{4}-\d{2}-\d{2}|slot:\d{2}:\d{2}:\d{2}|emp:\d+|emp:any|loc:[^|]+|book_cancel|book_back_services|book_back_employees|book_back_locations|book_confirm)$",
)
