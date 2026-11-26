"""Message and callback handlers for booking flow."""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

import src.handlers.booking as _booking
from src.handlers.booking.booking_core.services import _confirm_booking, _resolve_promo_price
from src.handlers.booking.booking_utils import _show_confirmation
from src.services.currency import format_price
from src.services.scheduler import Slot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

logger = logging.getLogger(__name__)


async def show_services_for_booking(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show available services for booking."""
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


async def handle_booking_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Main callback handler for booking flow."""
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()

    data = query.data
    if not data:
        return
    if not context.user_data:
        return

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
        await _confirm_booking(update, context)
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


booking_callback_handler = CallbackQueryHandler(
    handle_booking_callback,
    pattern=r"^(svc:\d+|date:\d{4}-\d{2}-\d{2}|slot:\d{2}:\d{2}:\d{2}|emp:\d+|emp:any|loc:[^|]+|book_cancel|book_back_services|book_back_employees|book_back_locations|book_back_slots|book_confirm)$",
)