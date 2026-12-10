from __future__ import annotations

import logging
import secrets
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

import src.handlers.booking as _booking
from src.handlers.booking.booking_notifications import _send_booking_notifications
from src.handlers.booking.booking_utils import _show_confirmation
from src.models.child import Appointment, Employee
from src.services.currency import format_price
from src.services.scheduler import Slot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def show_services_for_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message and not update.callback_query:
        return
    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
    sm = context.bot_data.get("_sessionmaker")
    services = await _booking._get_active_services(sm, cfg)
    if not services:
        text = "Trenutno nema dostupnih usluga."
        if update.callback_query:
            await update.callback_query.edit_message_text(text)
        elif update.message:
            await update.message.reply_text(text)
        return

    msg = "Izaberite uslugu:"
    price_texts = [
        await format_price(s.price, cfg) if s.price else "" for s in services
    ]
    if update.callback_query:
        await update.callback_query.edit_message_text(
            msg, reply_markup=_booking._build_service_keyboard(services, price_texts)
        )
    elif update.message:
        await update.message.reply_text(
            msg, reply_markup=_booking._build_service_keyboard(services, price_texts)
        )


async def handle_booking_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()

    data = query.data
    if not data:
        return
    if context.user_data is None:
        return

    if data == "book_cancel":
        context.user_data.clear()
        await query.edit_message_text("Zakazivanje otkazano.")
        return

    if data == "book_back_services":
        # Clear service and employee selection when going back to services
        context.user_data.pop("selected_service", None)
        context.user_data.pop("selected_employee_id", None)
        context.user_data.pop("selected_employee_name", None)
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

    if data == "book_back_slots":
        cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
        selected_date = context.user_data.get("selected_date")
        if selected_date is None:
            await show_services_for_booking(update, context)
            return
        slots = await _booking._get_available_slots(cfg, selected_date, context)
        has_emp = context.user_data.get("selected_employee_id") is not None
        has_loc = context.user_data.get("selected_location") is not None
        await query.edit_message_text(
            f"Dostupni termini za {selected_date.strftime('%d.%m.%Y')}:",
            reply_markup=_booking._build_slot_keyboard(
                slots, has_employee=has_emp, has_location=has_loc
            ),
        )
        return

    if data == "book_confirm":
        await _booking._confirm_booking(update, context)
        return

    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))

    if data.startswith("svc:"):
        idx = int(data.split(":")[1])
        sm = context.bot_data.get("_sessionmaker")
        services = await _booking._get_active_services(sm, cfg)
        if idx >= len(services):
            await query.edit_message_text("Usluga nije više dostupna.")
            return
        service_item = services[idx]
        context.user_data["selected_service"] = service_item
        employees = await _booking._get_employees_for_service(sm, cfg, service_item)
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
            f"Izabrali ste: {service_item.name}\nIzaberite datum:",
            reply_markup=_booking._build_date_keyboard(
                days_ahead=cfg.bot.booking_horizon_days,
                has_employee=has_emp,
                schedule=cfg.bot.schedule,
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
                days_ahead=cfg.bot.booking_horizon_days,
                has_employee=True,
                schedule=cfg.bot.schedule,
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
                schedule=cfg.bot.schedule,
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
                service_name = getattr(context.user_data.get("selected_service"), "name", "?")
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
                    schedule=cfg.bot.schedule,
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
        context.user_data["selected_slot"] = Slot(selected_date, slot_time, slot_end_dt.time())
        context.user_data["promo_price"] = await _resolve_promo_price(
            context, service, selected_date
        )
        await _show_confirmation(query, context)
        return


async def _resolve_promo_price(context, service_item, on_date) -> float | None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        return None
    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
    async with sm() as session:
        owner = await _booking._get_owner(session, cfg.bot.owner_id)
        if not owner:
            return None
        db_svc = await _booking._get_service(session, owner.id, service_item.name)
        if not db_svc:
            return None
    from src.handlers.promotion import _get_promo_price_for_service

    return await _get_promo_price_for_service(
        sm, owner.id, db_svc.id, service_item.price, on_date=on_date
    )


async def _confirm_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    if not context.user_data:
        return
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
    slot = context.user_data.get("selected_slot")
    service_item = context.user_data.get("selected_service")
    if not slot or not service_item:
        await query.edit_message_text("Greška: nedostaju podaci za zakazivanje.")
        return
    user = update.effective_user

    emp_telegram_id = None
    emp_obj = None

    async with sm() as session:
        owner = await _booking._get_owner(session, cfg.bot.owner_id)
        if not owner:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return

        db_svc = None
        if getattr(service_item, "id", None) is not None:
            db_svc = await _booking._get_service_by_id(session, owner.id, service_item.id)
        if db_svc is None:
            db_svc = await _booking._get_service(session, owner.id, service_item.name)
        if not db_svc:
            await query.edit_message_text("Greška: usluga nije pronađena.")
            return

        if user is not None and user.id is not None:
            existing = await session.execute(
                select(Appointment).where(
                    Appointment.client_telegram_id == user.id,
                    Appointment.appointment_date == slot.day,
                    Appointment.start_time == slot.start,
                    Appointment.status == "confirmed",
                )
            )
            if existing.scalar_one_or_none():
                await query.edit_message_text(
                    "Već imate zakazan termin u ovom terminu. Izaberite drugi termin."
                )
                return

        code = secrets.token_hex(16)

        emp_id = context.user_data.get("selected_employee_id")
        if emp_id == "any":
            emp_id = await _booking._assign_any_employee(session, slot, db_svc.id, owner.id)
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
            emp_result = await session.execute(select(Employee).where(Employee.id == emp_id))
            emp_obj = emp_result.scalar_one_or_none()
            if emp_obj:
                emp_telegram_id = emp_obj.telegram_id

        promo_price = context.user_data.get("promo_price")
        paid_price = promo_price if promo_price is not None else service_item.price
        await _booking.update_client_history(
            session,
            owner.id,
            user.id if user else None,
            user.full_name if user else "",
            "",
            paid_price,
        )
        await session.commit()

    if update.effective_chat:
        await _send_booking_notifications(
            query,
            context,
            cfg,
            slot,
            service_item,
            user,
            code,
            emp_id,
            emp_obj,
            emp_telegram_id,
            appointment,
            update.effective_chat.id,
            paid_price,
        )

    context.user_data.clear()


booking_callback_handler = CallbackQueryHandler(
    handle_booking_callback,
    pattern=r"^(svc:\d+|date:\d{4}-\d{2}-\d{2}|slot:\d{2}:\d{2}:\d{2}|emp:\d+|emp:any|loc:[^|]+|book_cancel|book_back_services|book_back_employees|book_back_locations|book_back_slots|book_confirm)$",
)
