from __future__ import annotations

from datetime import date

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.bot.child.owner_appointments import _owner_appointments_text
from src.models.child import Appointment


async def show_owner_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    owner_id = context.bot_data.get("_owner_db_id")
    if await _owner_appointments_text(sm, owner_id, None) is None:
        await update.message.reply_text("Nema predstojećih termina.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.owner_id == owner_id)
            .where(Appointment.appointment_date >= date.today())
            .where(Appointment.status == "confirmed")
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    for a in apts:
        date_str = a.appointment_date.strftime("%d.%m.%Y")
        time_str = a.start_time.strftime("%H:%M")
        name = a.client_name or "nepoznato"
        text = f"📅 {date_str} {time_str}\n👤 {name}"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✏️ Izmeni", callback_data=f"edit_sel:{a.id}")]])
        await update.message.reply_text(text, reply_markup=kb)