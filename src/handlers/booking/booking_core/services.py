"""Business logic for booking operations."""
from __future__ import annotations

import logging
import secrets
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

import src.handlers.booking as _booking
import src.handlers.booking.booking_core as _booking_core
from src.handlers.booking.booking_utils import _show_confirmation
from src.models.child import Appointment, Employee
from src.services.currency import format_price
from src.services.scheduler import Slot

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def _resolve_promo_price(
    context: ContextTypes.DEFAULT_TYPE, service_item, on_date: date
) -> float | None:
    """Resolve promotional price for a service on a specific date."""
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


async def _confirm_booking(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Confirm and create the booking appointment."""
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
        await _booking_core._send_booking_notifications(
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