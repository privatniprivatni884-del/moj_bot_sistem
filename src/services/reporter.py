from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import case, func, select

from src.config import load_config
from src.models.child import Appointment, BotQuestion, ClientHistory, FeatureRequest, UnmetDemand
from src.services.timezone import now_aware

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from telegram.ext import Application


@dataclass
class ReportData:
    text: str
    total_appointments: int = 0
    cancellations: int = 0
    completed: int = 0
    no_shows: int = 0
    new_clients: int = 0
    revenue: float = 0.0


logger = logging.getLogger(__name__)

REPORT_HOUR = 22  # 22:00


async def _send_owner_message(bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        logger.exception("Failed to send daily report to owner")


async def daily_report_loop(app: Application) -> None:
    while True:
        now = now_aware()
        target = now.replace(hour=REPORT_HOUR, minute=0, second=0, microsecond=0)
        if now > target:
            target += timedelta(days=1)
        wait = (target - now).total_seconds()
        logger.info("Next daily report at %s (in %d seconds)", target.isoformat(), wait)
        await asyncio.sleep(wait)

        owner_id = app.bot_data.get("_owner_id")
        if not owner_id:
            logger.warning("No owner_id set, skipping daily report")
            continue

        try:
            cfg = load_config(app.bot_data.get("_bot_id", "config"))
            result = await generate_daily_report(
                app.bot_data["_sessionmaker"],
                app.bot_data.get("_owner_db_id"),
                cfg=cfg,
            )
        except Exception:
            logger.exception("Daily report failed")
            continue

        if isinstance(result, str):
            await _send_owner_message(app.bot, owner_id, result)
            continue

        await _send_owner_message(app.bot, owner_id, result.text)
        try:
            review = await generate_daily_questions_review(
                app.bot_data["_sessionmaker"],
                app.bot_data.get("_owner_db_id"),
            )
            if review:
                await _send_owner_message(app.bot, owner_id, review)
        except Exception:
            logger.exception("Daily questions review failed")
        try:
            from src.services.registry_client import send_report_to_father

            await send_report_to_father(
                app.bot_data.get("_bot_id", "config"),
                result.total_appointments,
                result.new_clients,
                result.revenue,
                result.no_shows,
                father_api_url=cfg.father.api_url,
            )
        except Exception:
            logger.exception("Failed to send report to father")


async def generate_daily_report(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int | None,
    cfg=None,
) -> ReportData | str:
    if not sm:
        return "Dnevni izveštaj: baza nije dostupna."

    if cfg is None:
        from src.config import load_config

        cfg = load_config("config")
    from src.services.currency import format_price

    today = date.today()

    async with sm() as session:
        new_bookings = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.created_at) == today,
                    Appointment.status == "confirmed",
                )
            )
            or 0
        )

        cancellations = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.created_at) == today,
                    Appointment.status == "cancelled",
                )
            )
            or 0
        )

        completed = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.appointment_date) == today,
                    Appointment.status == "completed",
                )
            )
            or 0
        )

        no_shows = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.appointment_date) == today,
                    Appointment.status == "no_show",
                )
            )
            or 0
        )

        total_spent = (
            await session.scalar(
                select(func.coalesce(func.sum(ClientHistory.total_spent), 0)).where(
                    ClientHistory.owner_id == owner_id,
                )
            )
            or 0.0
        )

        new_clients_today = (
            await session.scalar(
                select(func.count(ClientHistory.id)).where(
                    ClientHistory.owner_id == owner_id,
                    func.date(ClientHistory.first_visit) == today,
                )
            )
            or 0
        )

        clients = (
            (
                await session.execute(
                    select(ClientHistory)
                    .where(ClientHistory.owner_id == owner_id)
                    .order_by(ClientHistory.total_visits.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )

        unmet = (
            await session.scalar(
                select(func.count(UnmetDemand.id)).where(
                    UnmetDemand.owner_id == owner_id,
                    func.date(UnmetDemand.created_at) == today,
                )
            )
            or 0
        )

        features = (
            await session.scalar(
                select(func.count(FeatureRequest.id)).where(
                    FeatureRequest.owner_id == owner_id,
                    func.date(FeatureRequest.created_at) == today,
                )
            )
            or 0
        )

    spent_text = await format_price(total_spent, cfg)
    lines = [
        f"📊 Dnevni izveštaj — {today.strftime('%d.%m.%Y')}",
        "",
        "📋 Statistika:",
        f"  • Novih termina: {new_bookings}",
        f"  • Otkazanih: {cancellations}",
        f"  • Dolazaka: {completed}",
        f"  • Nedolazaka: {no_shows}",
        f"  • Novih klijenata: {new_clients_today}",
        f"  • Ukupna potrošnja: {spent_text}",
        "",
        "👤 Klijenti (top 10):",
    ]
    for c in clients:
        spent = await format_price(c.total_spent, cfg)
        lines.append(f"  • {c.client_name} — {c.total_visits} poseta ({spent})")

    if unmet > 0 or features > 0:
        lines.extend(
            [
                "",
                "📥 Neprepoznate poruke:",
            ]
        )
        if unmet:
            lines.append(f"  • {unmet} neprepoznatih poruka")
        if features:
            lines.append(f"  • {features} detektovanih ograničenja")

    return ReportData(
        text="\n".join(lines),
        total_appointments=new_bookings,
        cancellations=cancellations,
        completed=completed,
        no_shows=no_shows,
        new_clients=new_clients_today,
        revenue=total_spent,
    )


async def generate_daily_questions_review(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int | None,
    today: date | None = None,
) -> str | None:
    if not sm or not owner_id:
        return None
    today = today or date.today()

    async with sm() as session:
        result = await session.execute(
            select(
                BotQuestion.normalized_text,
                func.count(BotQuestion.id),
                func.sum(case((BotQuestion.status == "answered", 1), else_=0)),
            )
            .where(
                BotQuestion.owner_id == owner_id,
                func.date(BotQuestion.created_at) == today,
                BotQuestion.normalized_text != "",
            )
            .group_by(BotQuestion.normalized_text)
            .order_by(func.count(BotQuestion.id).desc())
        )
        rows = result.all()

    if not rows:
        return None

    lines = [f"📥 Pregled pitanja — {today.strftime('%d.%m.%Y')}", ""]
    for text, count, answered in rows:
        answered = int(answered or 0)
        status = f" ({answered} odgovoreno)" if answered else ""
        lines.append(f"  • {count}x „{text}“{status}")
    return "\n".join(lines)
