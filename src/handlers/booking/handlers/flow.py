from __future__ import annotations

import logging
from datetime import date, time
from typing import TYPE_CHECKING

from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.handlers.booking.keyboards import (
    _back_data,
    _build_confirm_keyboard,
    _build_date_keyboard,
    _build_employee_keyboard,
    _build_location_keyboard,
    _build_service_keyboard,
    _build_slot_keyboard,
)
from src.handlers.booking.booking_utils import _show_confirmation
from src.models.child import Appointment, Employee
from src.services.currency import format_price
from src.services.scheduler import Slot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _b():
    """Get src.handlers.booking module dynamically to allow patching in tests."""
    import src.handlers.booking
    return src.handlers.booking


async def show_services_for_booking(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show available services for booking."""
    if not update.callback_query and not update.message:
        return
    b = _b()
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
    sm = context.bot_data.get("_sessionmaker")
    services = await b._get_active_services(sm, cfg)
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
            msg, reply_markup=b._build_service_keyboard(services, price_texts)
        )
    elif update.message:
        await update.message.reply_text(
            msg, reply_markup=b._build_service_keyboard(services, price_texts)
        )


async def handle_booking_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Main callback handler for the booking flow."""
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()

    if not query.data:
        return
    data = query.data
    if data == "book_cancel":
        if context.user_data:
            context.user_data.clear()
        await query.edit_message_text("Zakazivanje otkazano.")
        return

    if data == "book_back_services":
        await show_services_for_booking(update, context)
        return

    if data == "book_back_employees":
        await _handle_back_employees(update, context)
        return

    if data == "book_back_locations":
        await _handle_back_locations(update, context)
        return

    if data == "book_back_slots":
        await _handle_back_slots(update, context)
        return

    if data == "book_confirm":
        b = _b()
        await b._confirm_booking(update, context)
        return

    b = _b()
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))

    if data.startswith("svc:"):
        await _handle_service_selection(update, context, cfg, data)
        return

    if data.startswith("emp:"):
        await _handle_employee_selection(update, context, cfg, data)
        return

    if data.startswith("loc:"):
        await _handle_location_selection(update, context, cfg, data)
        return

    if data.startswith("date:"):
        await _handle_date_selection(update, context, cfg, data)
        return

    if data.startswith("slot:"):
        await _handle_slot_selection(update, context, cfg, data)
        return


async def _handle_back_employees(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle 'back to employees' navigation."""
    if not update.callback_query:
        return
    query = update.callback_query
    b = _b()
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
    if context.user_data is None:
        return
    service_item = context.user_data.get("selected_service")
    if service_item:
        sm = context.bot_data.get("_sessionmaker")
        employees = await b._get_employees_for_service(sm, cfg, service_item)
        if len(employees) >= 2:
            if context.user_data:
                context.user_data.pop("selected_employee_id", None)
                context.user_data.pop("selected_employee_name", None)
            if query.message:
                await query.edit_message_text(
                    "Izaberite zaposlenog:",
                    reply_markup=b._build_employee_keyboard(employees),
                )
            return
    await show_services_for_booking(update, context)


async def _handle_back_locations(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle 'back to locations' navigation."""
    if not update.callback_query:
        return
    query = update.callback_query
    b = _b()
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
    if context.user_data:
        context.user_data.pop("selected_location", None)
    sm = context.bot_data.get("_sessionmaker")
    locations = await b._get_locations_for_owner(sm, cfg)
    if len(locations) >= 2:
        has_emp = context.user_data.get("selected_employee_id") is not None if context.user_data else False
        if query.message:
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=b._build_location_keyboard(locations, has_employee=has_emp),
            )
        return
    await show_services_for_booking(update, context)


async def _handle_back_slots(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle 'back to slots' navigation."""
    if not update.callback_query:
        return
    query = update.callback_query
    b = _b()
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
    if context.user_data is None:
        return
    selected_date = context.user_data.get("selected_date")
    if selected_date is None:
        await show_services_for_booking(update, context)
        return
    slots = await b._get_available_slots(cfg, selected_date, context)
    has_emp = context.user_data.get("selected_employee_id") is not None
    has_loc = context.user_data.get("selected_location") is not None
    if query.message:
        await query.edit_message_text(
            f"Dostupni termini za {selected_date.strftime('%d.%m.%Y')}:",
            reply_markup=b._build_slot_keyboard(
                slots, has_employee=has_emp, has_location=has_loc
            ),
        )


async def _handle_service_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE, cfg, data: str
) -> None:
    """Handle service selection callback."""
    if not update.callback_query:
        return
    query = update.callback_query
    b = _b()
    idx = int(data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    services = await b._get_active_services(sm, cfg)
    if idx >= len(services):
        if query.message:
            await query.edit_message_text("Usluga nije više dostupna.")
        return
    service_item = services[idx]
    if context.user_data:
        context.user_data["selected_service"] = service_item
    employees = await b._get_employees_for_service(sm, cfg, service_item)
    if len(employees) >= 2:
        if query.message:
            await query.edit_message_text(
                "Izaberite zaposlenog:",
                reply_markup=b._build_employee_keyboard(employees),
            )
        return
    if len(employees) == 1:
        if context.user_data:
            context.user_data["selected_employee_id"] = employees[0].id
            context.user_data["selected_employee_name"] = employees[0].name
    has_emp = context.user_data.get("selected_employee_id") is not None if context.user_data else False
    sm = context.bot_data.get("_sessionmaker")
    locations = await b._get_locations_for_owner(sm, cfg)
    if len(locations) >= 2:
        if query.message:
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=b._build_location_keyboard(locations, has_employee=has_emp),
            )
        return
    if query.message:
        await query.edit_message_text(
            f"Izabrali ste: {service_item.name}\nIzaberite datum:",
            reply_markup=b._build_date_keyboard(
                days_ahead=cfg.bot.booking_horizon_days,
                has_employee=has_emp,
                schedule=cfg.bot.schedule,
            ),
        )


async def _handle_employee_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE, cfg, data: str
) -> None:
    """Handle employee selection callback."""
    if not update.callback_query:
        return
    query = update.callback_query
    b = _b()
    raw = data[4:]
    if raw == "any":
        if context.user_data:
            context.user_data["selected_employee_id"] = "any"
            context.user_data["selected_employee_name"] = "Bilo ko"
    else:
        if context.user_data:
            context.user_data["selected_employee_id"] = int(raw)
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
    sm = context.bot_data.get("_sessionmaker")
    locations = await b._get_locations_for_owner(sm, cfg)
    if len(locations) >= 2:
        if query.message:
            await query.edit_message_text(
                "Izaberite lokaciju:",
                reply_markup=b._build_location_keyboard(locations, has_employee=True),
            )
        return
    if query.message:
        await query.edit_message_text(
            "Izaberite datum:",
            reply_markup=b._build_date_keyboard(
                days_ahead=cfg.bot.booking_horizon_days,
                has_employee=True,
                schedule=cfg.bot.schedule,
            ),
        )


async def _handle_location_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE, cfg, data: str
) -> None:
    """Handle location selection callback."""
    query = update.callback_query
    b = _b()
    if context.user_data is None:
        return
    loc_name = data[4:]
    context.user_data["selected_location"] = loc_name
    has_emp = context.user_data.get("selected_employee_id") is not None
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
    await query.edit_message_text(
        f"Izabrali ste: {loc_name}\nIzaberite datum:",
        reply_markup=b._build_date_keyboard(
            days_ahead=cfg.bot.booking_horizon_days,
            has_employee=has_emp,
            has_location=True,
            schedule=cfg.bot.schedule,
        ),
    )


async def _handle_date_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE, cfg, data: str
) -> None:
    """Handle date selection callback."""
    query = update.callback_query
    b = _b()
    selected_date = date.fromisoformat(data.split(":")[1])
    if context.user_data:
        context.user_data["selected_date"] = selected_date
    slots = await b._get_available_slots(cfg, selected_date, context)
    if context.user_data is None:
        return
    if not slots:
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            service_name = context.user_data.get("selected_service", {}).get("name", "?")
            await b.log_feature_request(
                sm,
                cfg.bot.owner_id,
                "booking_overflow",
                f"Nema slobodnih termina za {selected_date.isoformat()} — usluga: {service_name}",
            )
        has_emp = context.user_data.get("selected_employee_id") is not None
        has_loc = context.user_data.get("selected_location") is not None
        cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
        await query.edit_message_text(
            "Nema slobodnih termina za izabrani datum.\nIzaberite drugi datum:",
            reply_markup=b._build_date_keyboard(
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
        reply_markup=b._build_slot_keyboard(
            slots, has_employee=has_emp, has_location=has_loc
        ),
    )


async def _handle_slot_selection(
    update: Update, context: ContextTypes.DEFAULT_TYPE, cfg, data: str
) -> None:
    """Handle time slot selection callback."""
    query = update.callback_query
    b = _b()
    if context.user_data is None:
        return
    raw = data[5:]
    parts = raw.split(":")
    slot_time = time(int(parts[0]), int(parts[1]), int(parts[2]))
    service = context.user_data["selected_service"]
    selected_date = context.user_data["selected_date"]
    total = service.duration_minutes + getattr(service, "buffer_minutes", 0)
    from datetime import datetime, timedelta

    slot_end_dt = datetime.combine(selected_date, slot_time) + timedelta(minutes=total)
    context.user_data["selected_slot"] = Slot(selected_date, slot_time, slot_end_dt.time())
    context.user_data["promo_price"] = await b._resolve_promo_price(
        context, service, selected_date
    )
    await _show_confirmation(query, context)


booking_callback_handler = CallbackQueryHandler(
    handle_booking_callback,
    pattern=r"^(svc:\d+|date:\d{4}-\d{2}-\d{2}|slot:\d{2}:\d{2}:\d{2}|emp:\d+|emp:any|loc:[^|]+|book_cancel|book_back_services|book_back_employees|book_back_locations|book_back_slots|book_confirm)$",
)