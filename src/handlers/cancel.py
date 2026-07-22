from __future__ import annotations

import logging
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import Appointment
from src.services.feature_request import log_feature_request

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    args = context.args
    if not args:
        await update.message.reply_text(
            "Unesite šifru za otkazivanje:\n"
            "/otkazi <šifra>\n\n"
            "Šifru ste dobili prilikom zakazivanja."
        )
        return

    code = args[0]
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(
            select(Appointment).where(Appointment.cancellation_code == code)
        )
        apt = result.scalar_one_or_none()
        if not apt:
            await update.message.reply_text("Šifra nije ispravna. Proverite i pokušajte ponovo.")
            return

        if apt.status == "cancelled":
            await update.message.reply_text("Ovaj termin je već otkazan.")
            return

        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        deadline = cfg.bot.cancel_deadline_min
        apt_dt = datetime.combine(apt.appointment_date, apt.start_time)
        now = datetime.now()
        mins_left = (apt_dt - now).total_seconds() / 60
        if mins_left < deadline:
            await log_feature_request(
                sm,
                cfg.bot.owner_id,
                "cancel_deadline",
                f"Otkazivanje termina {apt.appointment_date.isoformat()} u {apt.start_time.strftime('%H:%M')} — manje od {deadline}min pre termina",
            )
            await update.message.reply_text(
                f"Otkazivanje nije moguće — manje od {deadline} minuta do termina.\n"
                "Kontaktirajte salon direktno."
            )
            return

        apt.status = "cancelled"
        await session.commit()

    await update.message.reply_text(
        f"Termin {apt.appointment_date.strftime('%d.%m.%Y')} u "
        f"{apt.start_time.strftime('%H:%M')} je otkazan."
    )


async def show_my_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        msg = "Greška: baza podataka nije dostupna."
        if update.callback_query:
            await update.callback_query.edit_message_text(msg)
        else:
            await update.message.reply_text(msg)
        return

    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.client_telegram_id == user.id)
            .where(Appointment.status == "confirmed")
            .where(Appointment.appointment_date >= date.today())
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()

    if not apts:
        msg = "Nemate zakazanih termina."
        if update.callback_query:
            await update.callback_query.edit_message_text(msg)
        else:
            await update.message.reply_text(msg)
        return

    buttons = []
    for a in apts:
        label = f"{a.appointment_date.strftime('%d.%m')} {a.start_time.strftime('%H:%M')}"
        buttons.append([InlineKeyboardButton(label, callback_data=f"myapt:confirm:{a.id}")])
    buttons.append([InlineKeyboardButton("❌ Odustani", callback_data="myapt:cancel")])

    msg = "Izaberite termin za otkazivanje:"
    if update.callback_query:
        await update.callback_query.edit_message_text(msg, reply_markup=InlineKeyboardMarkup(buttons))
    else:
        await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(buttons))


async def handle_my_apt_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "myapt:cancel":
        await query.edit_message_text("Otkazivanje otkazano.")
        return

    if data.startswith("myapt:confirm:"):
        apt_id = int(data.split(":")[2])
        sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
        if not sm:
            await query.edit_message_text("Greška: baza podataka nije dostupna.")
            return

        async with sm() as session:
            result = await session.execute(
                select(Appointment).where(Appointment.id == apt_id)
            )
            apt = result.scalar_one_or_none()
            if not apt or apt.status == "cancelled":
                await query.edit_message_text("Termin nije pronađen ili je već otkazan.")
                return

            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            deadline = cfg.bot.cancel_deadline_min
            apt_dt = datetime.combine(apt.appointment_date, apt.start_time)
            now = datetime.now()
            mins_left = (apt_dt - now).total_seconds() / 60
            if mins_left < deadline:
                await log_feature_request(
                    sm,
                    cfg.bot.owner_id,
                    "cancel_deadline",
                    f"Otkazivanje termina {apt.appointment_date.isoformat()} u {apt.start_time.strftime('%H:%M')} — manje od {deadline}min pre termina",
                )
                await query.edit_message_text(
                    f"Otkazivanje nije moguće — manje od {deadline} minuta do termina.\n"
                    "Kontaktirajte salon direktno."
                )
                return

            apt.status = "cancelled"
            await session.commit()

        await query.edit_message_text(
            f"Termin {apt.appointment_date.strftime('%d.%m.%Y')} u "
            f"{apt.start_time.strftime('%H:%M')} je otkazan."
        )


cancel_handler = CommandHandler("otkazi", cmd_cancel)
cancel_callback_handler = CallbackQueryHandler(
    handle_my_apt_callback, pattern=r"^myapt:"
)
