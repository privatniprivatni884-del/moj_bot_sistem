"""Booking notifications: ICS generation and post-booking notification flow."""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timezone

from telegram import InputFile

from src.services.currency import format_price
from src.services.notifications import record_undelivered
from src.services.registry_client import send_event_to_father
from src.services.scheduler import Slot

logger = logging.getLogger(__name__)


def _generate_ics(
    slot: Slot, service_name: str, location: str, client_name: str = ""
) -> str:
    import zoneinfo

    tz = zoneinfo.ZoneInfo("Europe/Belgrade")
    dt_start = datetime.combine(slot.day, slot.start).replace(tzinfo=tz)
    dt_end = datetime.combine(slot.day, slot.end).replace(tzinfo=tz)
    now_utc = datetime.now(tz).astimezone(timezone.utc)
    uid = secrets.token_hex(16)
    summary = service_name
    if client_name:
        summary = f"{service_name} — {client_name}"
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
        f"SUMMARY:{summary}\r\n"
        f"LOCATION:{location or ''}\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


async def _send_booking_notifications(
    query,
    context,
    cfg,
    slot: Slot,
    service_item,
    user,
    code: str,
    emp_id,
    emp_obj,
    emp_telegram_id,
    appointment,
    chat_id,
    paid_price: float | None = None,
) -> None:
    price = paid_price if paid_price is not None else service_item.price
    price_text = await format_price(price, cfg)
    lines = [
        "✅ Termin uspešno zakazan!",
        "",
        f"Usluga: {service_item.name}",
        f"Datum: {slot.day.strftime('%d.%m.%Y')}",
        f"Vreme: {slot.start.strftime('%H:%M')} - {slot.end.strftime('%H:%M')}",
        f"Cena: {price_text}",
        "",
        f"Šifra za otkazivanje: {code}",
    ]
    await query.edit_message_text("\n".join(lines))

    loc_name = context.user_data.get("selected_location", "")
    ics_location = loc_name or cfg.bot.location
    ics_content = _generate_ics(slot, service_item.name, ics_location)
    await context.bot.send_document(
        chat_id=chat_id,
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
            if tg == emp_telegram_id:
                emp_ics = _generate_ics(
                    slot, service_item.name, ics_location, client_name=client_name
                )
                await context.bot.send_document(
                    chat_id=tg,
                    document=InputFile(emp_ics.encode("utf-8"), filename="termin.ics"),
                    caption="📅 Vaš zakazani termin. Dodajte u kalendar.",
                )
        except Exception as exc:
            logger.warning("Failed to notify %s: %s", tg, exc)
            if tg == cfg.bot.owner_id:
                try:
                    await record_undelivered(
                        context.bot_data.get("_sessionmaker"),
                        context.bot_data.get("_owner_db_id"),
                        context.bot_data.get("_bot_id", "config"),
                        notif,
                    )
                except Exception as rec_exc:
                    logger.warning("Failed to record undelivered owner message: %s", rec_exc)

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "appointment_booked",
        {
            "service": service_item.name,
            "date": slot.day.isoformat(),
            "time": slot.start.strftime("%H:%M"),
            "employee_name": emp_obj.name if isinstance(emp_id, int) and emp_obj else None,
            "client_name": client_name,
            "client_telegram_id": (
                appointment.client_telegram_id
                if appointment is not None
                else (user.id if user else None)
            ),
        },
    )
