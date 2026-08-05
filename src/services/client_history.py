from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import select

from src.config import load_config
from src.models.child import Appointment, ClientHistory
from src.services.timezone import now_aware

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from telegram.ext import Application

logger = logging.getLogger(__name__)

NO_SHOW_INTERVAL_SECONDS = 600  # 10 min
NO_SHOW_GRACE_MINUTES = 120  # 2h grace after appointment end


async def no_show_loop(app: Application) -> None:
    while True:
        try:
            await check_no_shows(app)
        except Exception:
            logger.exception("No-show check failed")
        await asyncio.sleep(NO_SHOW_INTERVAL_SECONDS)


async def check_no_shows(app: Application) -> None:
    sm: async_sessionmaker[AsyncSession] | None = app.bot_data.get("_sessionmaker")
    if not sm:
        return

    cfg = load_config(app.bot_data.get("_bot_id", "config"))
    tz = ZoneInfo(cfg.bot.timezone)
    cutoff = now_aware(cfg.bot.timezone) - timedelta(minutes=NO_SHOW_GRACE_MINUTES)
    async with sm() as session:
        result = await session.execute(
            select(Appointment).where(
                Appointment.status == "confirmed",
                Appointment.appointment_date <= cutoff.date(),
            )
        )
        candidates = list(result.scalars().all())

    for apt in candidates:
        apt_end = datetime.combine(apt.appointment_date, apt.end_time, tzinfo=tz)
        if apt_end > cutoff:
            continue

        logger.info("Marking appointment %s as no_show", apt.id)
        async with sm() as session:
            await _increment_no_show(session, apt.owner_id, apt.client_telegram_id, apt.client_name)
            result = await session.execute(select(Appointment).where(Appointment.id == apt.id))
            db_apt = result.scalar_one_or_none()
            if db_apt:
                db_apt.status = "no_show"
            await session.commit()

        logger.info("Marked appointment %s as no_show", apt.id)


async def _increment_no_show(
    session: AsyncSession,
    owner_id: int,
    client_telegram_id: int | None,
    client_name: str,
) -> None:
    if client_telegram_id:
        result = await session.execute(
            select(ClientHistory).where(
                ClientHistory.owner_id == owner_id,
                ClientHistory.client_telegram_id == client_telegram_id,
            )
        )
        ch = result.scalar_one_or_none()
    else:
        result = await session.execute(
            select(ClientHistory).where(
                ClientHistory.owner_id == owner_id,
                ClientHistory.client_name == client_name,
            )
        )
        ch = result.scalar_one_or_none()

    if ch:
        ch.total_no_shows += 1


async def update_client_history(
    session: AsyncSession,
    owner_id: int,
    client_telegram_id: int | None,
    client_name: str,
    client_phone: str,
    service_price: float,
) -> None:
    if client_telegram_id:
        result = await session.execute(
            select(ClientHistory).where(
                ClientHistory.owner_id == owner_id,
                ClientHistory.client_telegram_id == client_telegram_id,
            )
        )
        ch = result.scalar_one_or_none()
    else:
        result = await session.execute(
            select(ClientHistory).where(
                ClientHistory.owner_id == owner_id,
                ClientHistory.client_name == client_name,
                ClientHistory.client_phone == client_phone,
            )
        )
        ch = result.scalar_one_or_none()

    now = now_aware().replace(tzinfo=None)

    if ch:
        ch.total_visits += 1
        ch.total_spent += service_price
        ch.last_visit = now
        if not ch.first_visit:
            ch.first_visit = now
    else:
        ch = ClientHistory(
            owner_id=owner_id,
            client_telegram_id=client_telegram_id,
            client_name=client_name,
            client_phone=client_phone,
            total_visits=1,
            total_spent=service_price,
            first_visit=now,
            last_visit=now,
        )
        session.add(ch)
