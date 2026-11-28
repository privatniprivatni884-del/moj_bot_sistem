from __future__ import annotations

import logging
from datetime import date, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.config import load_config
from src.models.child import Appointment, Employee
from src.services.feature_request import log_feature_request
from src.services.registry_client import send_event_to_father
from src.services.timezone import now_aware

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


async def _notify_employee_cancelled(
    context: ContextTypes.DEFAULT_TYPE,
    sm: async_sessionmaker[AsyncSession],
    apt: Appointment,
) -> None:
    if not apt.employee_id:
        return
    try:
        async with sm() as session:
            result = await session.execute(
                select(Employee).where(Employee.id == apt.employee_id, Employee.is_active)
            )
            emp = result.scalar_one_or_none()
            if not emp or not emp.telegram_id:
                return
            telegram_id = emp.telegram_id
        client_name = apt.client_name or "nepoznato"
        await context.bot.send_message(
            chat_id=telegram_id,
            text=(
                f"❌ Otkazan termin:\n"
                f"{apt.appointment_date.strftime('%d.%m.%Y')} "
                f"{apt.start_time.strftime('%H:%M')}\n"
                f"Klijent: {client_name}"
            ),
        )
    except Exception as exc:
        logger.warning("Failed to notify employee %s about cancellation: %s", apt.employee_id, exc)


async def cmd_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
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
        deadline = getattr(cfg.bot, "cancel_deadline_min", 0)
        tz = ZoneInfo(cfg.bot.timezone)
        apt_dt = datetime.combine(apt.appointment_date, apt.start_time, tzinfo=tz)
        now = now_aware(cfg.bot.timezone)
        mins_left = (apt_dt - now).total_seconds() / 60
        if mins_left < deadline:
            bot_id = context.bot_data.get("_bot_id")
            await log_feature_request(
                sm,
                cfg.bot.owner_id,
                "cancel_deadline",
                f"Otkazivanje termina {apt.appointment_date.isoformat()} u {apt.start_time.strftime('%H:%M')} — manje od {deadline}min pre termina",
                bot_id=bot_id,
            )
            await update.message.reply_text(
                f"Otkazivanje nije moguće — manje od {deadline} minuta do termina.\n"
                "Kontaktirajte salon direktno."
            )
            return

        apt.status = "cancelled"
        await session.commit()

    await _notify_employee_cancelled(context, sm, apt)

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "appointment_cancelled",
        {
            "appointment_id": apt.id,
            "date": apt.appointment_date.isoformat(),
            "time": apt.start_time.strftime("%H:%M"),
            "client_telegram_id": apt.client_telegram_id,
            "client_name": apt.client_name,
        },
    )

    msg = (
        f"Termin {apt.appointment_date.strftime('%d.%m.%Y')} u "
        f"{apt.start_time.strftime('%H:%M')} je otkazan."
    )
    if apt.recurring_rule_id is not None:
        msg += (
            "\n\nNapomena: ovaj termin je deo serije ponavljajućih termina. "
            "Za otkazivanje svih budućih termina koristite meni."
        )
    if update.message:
        await update.message.reply_text(msg)


async def show_my_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.bot.child.ui_labels import close_markup

    user = update.effective_user
    if not user:
        return
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        msg = "Greška: baza podataka nije dostupna."
        if update.callback_query:
            if update.callback_query.message:
                await update.callback_query.edit_message_text(msg)
        elif update.message:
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
            if update.callback_query.message:
                await update.callback_query.edit_message_text(msg, reply_markup=close_markup())
        elif update.message:
            await update.message.reply_text(msg, reply_markup=close_markup())
        return

    buttons = []
    for a in apts:
        label = f"{a.appointment_date.strftime('%d.%m')} {a.start_time.strftime('%H:%M')}"
        if a.recurring_rule_id is not None:
            label += " 🔄"
        buttons.append([InlineKeyboardButton(label, callback_data=f"myapt:confirm:{a.id}")])
    buttons.append(
        [InlineKeyboardButton(_label("cancel_action"), callback_data="myapt:cancel")]
    )
    buttons.extend(close_markup().inline_keyboard)

    msg = "Izaberite termin za otkazivanje:"
    if update.callback_query:
        if update.callback_query.message:
            await update.callback_query.edit_message_text(
                msg, reply_markup=InlineKeyboardMarkup(buttons)
            )
    elif update.message:
        await update.message.reply_text(msg, reply_markup=InlineKeyboardMarkup(buttons))


async def handle_my_apt_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    data = query.data

    if data == "myapt:cancel":
        if query.message:
            await query.edit_message_text("Otkazivanje otkazano.")
        return

    if data.startswith("myapt:confirm:"):
        apt_id = int(data.split(":")[2])
        sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
        if not sm:
            if query.message:
                await query.edit_message_text("Greška: baza podataka nije dostupna.")
            return

        async with sm() as session:
            result = await session.execute(select(Appointment).where(Appointment.id == apt_id))
            apt = result.scalar_one_or_none()
            if not apt or apt.status == "cancelled":
                if query.message:
                    await query.edit_message_text("Termin nije pronađen ili je već otkazan.")
                return

            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            deadline = getattr(cfg.bot, "cancel_deadline_min", 0)
            tz = ZoneInfo(cfg.bot.timezone)
            apt_dt = datetime.combine(apt.appointment_date, apt.start_time, tzinfo=tz)
            now = now_aware(cfg.bot.timezone)
            mins_left = (apt_dt - now).total_seconds() / 60
            if mins_left < deadline:
                bot_id = context.bot_data.get("_bot_id")
                await log_feature_request(
                    sm,
                    cfg.bot.owner_id,
                    "cancel_deadline",
                    f"Otkazivanje termina {apt.appointment_date.isoformat()} u {apt.start_time.strftime('%H:%M')} — manje od {deadline}min pre termina",
                    bot_id=bot_id,
                )
                if query.message:
                    await query.edit_message_text(
                        f"Otkazivanje nije moguće — manje od {deadline} minuta do termina.\n"
                        "Kontaktirajte salon direktno."
                    )
                return

            if apt.recurring_rule_id is not None:
                if context.user_data:
                    context.user_data["_cancel_recurring_apt_id"] = apt.id
                if query.message:
                    await query.edit_message_text(
                        "Ovaj termin se ponavlja. Želite li da otkažete samo ovaj ili "
                        "sve buduće termine?",
                        reply_markup=InlineKeyboardMarkup(
                            [
                                [
                                    InlineKeyboardButton(
                                        _label("recurring_single"),
                                        callback_data=f"myapt:recurring_scope:{apt.id}:single",
                                    )
                                ],
                                [
                                    InlineKeyboardButton(
                                        _label("recurring_all"),
                                        callback_data=f"myapt:recurring_scope:{apt.id}:all",
                                    )
                                ],
                                [
                                    InlineKeyboardButton(
                                        _label("cancel_action"), callback_data="myapt:cancel"
                                    )
                                ],
                            ]
                        ),
                    )
                return

            apt.status = "cancelled"
            await session.commit()

        await _notify_employee_cancelled(context, sm, apt)

        await send_event_to_father(
            context.bot_data.get("_bot_id", "config"),
            "appointment_cancelled",
            {
                "appointment_id": apt.id,
                "date": apt.appointment_date.isoformat(),
                "time": apt.start_time.strftime("%H:%M"),
                "client_telegram_id": apt.client_telegram_id,
                "client_name": apt.client_name,
            },
        )

        if query.message:
            await query.edit_message_text(
                f"Termin {apt.appointment_date.strftime('%d.%m.%Y')} u "
                f"{apt.start_time.strftime('%H:%M')} je otkazan."
            )
        return

    if data.startswith("myapt:recurring_scope:"):
        parts = data.split(":")
        apt_id = int(parts[2])
        scope = parts[3]
        sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
        if not sm:
            if query.message:
                await query.edit_message_text("Greška: baza podataka nije dostupna.")
            return

        async with sm() as session:
            result = await session.execute(select(Appointment).where(Appointment.id == apt_id))
            apt = result.scalar_one_or_none()
            if not apt or apt.status == "cancelled":
                if query.message:
                    await query.edit_message_text("Termin nije pronađen ili je već otkazan.")
                return

            if scope == "single":
                apt.status = "cancelled"
                await session.commit()
                await _notify_employee_cancelled(context, sm, apt)
                await send_event_to_father(
                    context.bot_data.get("_bot_id", "config"),
                    "appointment_cancelled",
                    {
                        "appointment_id": apt.id,
                        "date": apt.appointment_date.isoformat(),
                        "time": apt.start_time.strftime("%H:%M"),
                        "client_telegram_id": apt.client_telegram_id,
                        "client_name": apt.client_name,
                    },
                )
                if query.message:
                    await query.edit_message_text(
                        f"Samo ovaj termin ({apt.appointment_date.strftime('%d.%m.%Y')} u "
                        f"{apt.start_time.strftime('%H:%M')}) je otkazan. "
                        "Budući termini i dalje važe."
                    )
                return

            if scope == "all" and apt.recurring_rule_id is not None:
                from sqlalchemy import update as sqlalchemy_update

                await session.execute(
                    sqlalchemy_update(Appointment)
                    .where(Appointment.recurring_rule_id == apt.recurring_rule_id)
                    .where(Appointment.appointment_date >= apt.appointment_date)
                    .where(Appointment.status == "confirmed")
                    .values(status="cancelled")
                )
                from src.models.child import RecurringRule

                await session.execute(
                    sqlalchemy_update(RecurringRule)
                    .where(RecurringRule.id == apt.recurring_rule_id)
                    .values(is_active=False)
                )
                await session.commit()
                await _notify_employee_cancelled(context, sm, apt)
                await send_event_to_father(
                    context.bot_data.get("_bot_id", "config"),
                    "appointment_cancelled",
                    {
                        "appointment_id": apt.id,
                        "date": apt.appointment_date.isoformat(),
                        "time": apt.start_time.strftime("%H:%M"),
                        "recurring_rule_id": apt.recurring_rule_id,
                        "client_telegram_id": apt.client_telegram_id,
                        "client_name": apt.client_name,
                    },
                )
                if query.message:
                    await query.edit_message_text("Svi budući termini u ovoj seriji su otkazani.")


cancel_callback_handler = CallbackQueryHandler(handle_my_apt_callback, pattern=r"^myapt:")
