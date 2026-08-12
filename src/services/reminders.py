from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from src.config import load_config
from src.models.child import Appointment
from src.services.notifications import flush_undelivered
from src.services.timezone import now_aware

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from telegram.ext import Application

logger = logging.getLogger(__name__)

REMINDER_INTERVAL_SECONDS = 300  # 5 min


async def reminder_loop(app: Application) -> None:
    while True:
        try:
            await check_and_send_reminders(app)
        except Exception:
            logger.exception("Reminder check failed")
        await asyncio.sleep(REMINDER_INTERVAL_SECONDS)


async def check_and_send_reminders(app: Application) -> None:
    sm: async_sessionmaker[AsyncSession] | None = app.bot_data.get("_sessionmaker")
    if not sm:
        return

    cfg = load_config(app.bot_data.get("_bot_id", "config"))
    owner_db_id = app.bot_data.get("_owner_db_id")
    if owner_db_id is not None:
        try:
            await flush_undelivered(sm, owner_db_id, app.bot, cfg)
        except Exception:
            logger.exception("Failed to flush undelivered owner messages")
    tz = ZoneInfo(cfg.bot.timezone)
    now = now_aware(cfg.bot.timezone)
    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .options(joinedload(Appointment.service))
            .where(
                Appointment.status == "confirmed",
                Appointment.client_telegram_id.isnot(None),
            )
        )
        appointments = list(result.scalars().all())

    bot = app.bot
    for apt in appointments:
        if not apt.client_telegram_id:
            continue
        apt_dt = datetime.combine(apt.appointment_date, apt.start_time, tzinfo=tz)
        service_name = apt.service.name if apt.service else "Usluga"

        # 24h reminder
        if not apt.reminder_sent_24h and timedelta(hours=22) <= apt_dt - now <= timedelta(hours=26):
            text = (
                f"🔔 Podsetnik: sutra u {apt.start_time.strftime('%H:%M')} "
                f"— {service_name}.\n"
                f"Šifra za otkazivanje: {apt.cancellation_code}"
            )
            try:
                await bot.send_message(chat_id=apt.client_telegram_id, text=text)
            except Exception:
                logger.warning("Failed to send 24h reminder to %s", apt.client_telegram_id)
                continue
            async with sm() as session:
                await _mark_reminder_sent(session, apt.id, "24h")

        # 2h reminder
        if not apt.reminder_sent_2h and timedelta(hours=1.5) <= apt_dt - now <= timedelta(
            hours=2.5
        ):
            text = f"🔔 Podsetnik: danas u {apt.start_time.strftime('%H:%M')} — {service_name}."
            try:
                await bot.send_message(chat_id=apt.client_telegram_id, text=text)
            except Exception:
                logger.warning("Failed to send 2h reminder to %s", apt.client_telegram_id)
                continue
            async with sm() as session:
                await _mark_reminder_sent(session, apt.id, "2h")


async def _mark_reminder_sent(session: AsyncSession, apt_id: int, which: str) -> None:
    result = await session.execute(select(Appointment).where(Appointment.id == apt_id))
    apt = result.scalar_one_or_none()
    if not apt:
        return
    if which == "24h":
        apt.reminder_sent_24h = True
    else:
        apt.reminder_sent_2h = True
    await session.commit()
