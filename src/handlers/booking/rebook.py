from __future__ import annotations

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.handlers.booking.keyboards import (
    _build_date_keyboard,
    _build_location_keyboard,
)
from src.models.child import Appointment


def _b():
    """Get src.handlers.booking module dynamically to allow patching in tests."""
    import src.handlers.booking
    return src.handlers.booking


async def handle_rebook_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    appt_id = int(query.data.split(":", 1)[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if apt is None or apt.client_telegram_id != update.effective_user.id:
        await query.edit_message_text("Ovo nije vaš termin.")
        return

    b = _b()
    cfg = b.load_config(context.bot_data.get("_bot_id", "config"))
    services = await b._get_active_services(sm, cfg)
    service_item = next(
        (s for s in services if getattr(s, "id", None) == apt.service_id), None
    )
    if service_item is None:
        await query.edit_message_text("Usluga više nije dostupna.")
        return

    context.user_data["selected_service"] = service_item
    context.user_data["selected_employee_id"] = apt.employee_id
    context.user_data["selected_employee_name"] = None

    has_emp = apt.employee_id is not None
    locations = await b._get_locations_for_owner(sm, cfg)
    if len(locations) >= 2:
        await query.edit_message_text(
            "Izaberite lokaciju:",
            reply_markup=b._build_location_keyboard(locations, has_employee=has_emp),
        )
        return
    await query.edit_message_text(
        f"Izabrali ste: {service_item.name}\nIzaberite datum:",
        reply_markup=b._build_date_keyboard(
            days_ahead=cfg.bot.booking_horizon_days,
            has_employee=has_emp,
            schedule=cfg.bot.schedule,
        ),
    )