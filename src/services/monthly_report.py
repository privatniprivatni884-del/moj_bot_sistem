from __future__ import annotations

import asyncio
import logging
from calendar import monthrange
from datetime import date, datetime, timezone

from sqlalchemy import case, func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import BotQuestion, BotRegistry, DailyReport, MonthlyReport
from src.security import decrypt_token
from src.services.monthly_metrics import compute_monthly_metrics
from src.services.telegram_sender import send_telegram

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 3600


def _format_report(report: MonthlyReport, business_name: str) -> str:
    rate = f"{report.cancellation_rate:.1%}" if report.cancellation_rate is not None else "—"
    conversion = f"{report.conversion_rate:.1f}%" if report.conversion_rate is not None else "—"
    return (
        f"📊 *MESEČNI IZVEŠTAJ* — {business_name}\n"
        f"Period: {report.month}\n\n"
        f"📈 Statistika:\n"
        f"  Ukupno termina: {report.total_appointments}\n"
        f"  Novih klijenata: {report.new_clients}\n"
        f"  Povratnih klijenata: {report.returning_clients}\n\n"
        f"💬 Pitanja: {report.questions_total or 0} (odgovoreno {report.questions_answered or 0})\n"
        f"  Klijenata sa zakazivanjem: {report.clients_with_bookings or 0}\n"
        f"  Klijenata sa otkazom: {report.clients_with_cancellations or 0}\n"
        f"  Stopa otkaza: {rate}\n"
        f"  Ušli, nisu zakazali: {report.visited_not_booked or 0}\n"
        f"  Posetilo bota: {report.visited_clients or 0}\n"
        f"  Konverzija poseta: {conversion}\n\n"
        f"💰 Prihod: {report.total_revenue:.0f} RSD"
    )


async def _format_monthly_presek(
    sm, bot_id: str, year: int, month: int
) -> str | None:
    start_dt = datetime(year, month, 1, 0, 0, tzinfo=timezone.utc)
    end_dt = datetime(
        year, month, monthrange(year, month)[1], 23, 59, 59, tzinfo=timezone.utc
    )

    async with sm() as session:
        result = await session.execute(
            select(
                BotQuestion.question,
                func.count(BotQuestion.id),
                func.sum(case((BotQuestion.answered.is_(True), 1), else_=0)),
            )
            .where(
                BotQuestion.bot_id == bot_id,
                BotQuestion.created_at >= start_dt,
                BotQuestion.created_at <= end_dt,
                BotQuestion.question != "",
            )
            .group_by(BotQuestion.question)
            .order_by(func.count(BotQuestion.id).desc())
        )
        rows = result.all()

    if not rows:
        return None

    lines = [f"📥 Mesečni pregled pitanja — {year}-{month:02d}", ""]
    for question, count, answered in rows:
        answered = int(answered or 0)
        status = f" ({answered} odgovoreno)" if answered else ""
        lines.append(f"  • {count}x „{question}“{status}")
    return "\n".join(lines)


async def _aggregate_and_save(
    db_cfg: DatabaseConfig, bot: BotRegistry, year: int, month: int
) -> MonthlyReport | None:
    month_str = f"{year}-{month:02d}"
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        existing = await session.execute(
            select(MonthlyReport).where(
                MonthlyReport.bot_id == bot.bot_id,
                MonthlyReport.month == month_str,
            )
        )
        if existing.scalar_one_or_none():
            logger.info("Monthly report for %s/%s already exists", bot.bot_id, month_str)
            return None

        result = await session.execute(
            select(
                func.sum(DailyReport.total_appointments),
                func.sum(DailyReport.revenue),
                func.sum(DailyReport.new_clients),
            ).where(
                DailyReport.bot_id == bot.bot_id,
                func.extract("year", DailyReport.created_at) == year,
                func.extract("month", DailyReport.created_at) == month,
            )
        )
        row = result.one()
        total = int(row[0] or 0)
        revenue = round(float(row[1] or 0), 2)
        new_clients = int(row[2] or 0)

        returning = max(0, total - new_clients)

    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    metrics = await compute_monthly_metrics(sm, bot.bot_id, start, end)

    # RPT-3: calculate conversion_rate
    visited_clients = metrics["visited_clients"]
    booked_clients = metrics["booked_clients"]
    conversion_rate = round(booked_clients / visited_clients * 100, 1) if visited_clients > 0 else None

    report = MonthlyReport(
        bot_id=bot.bot_id,
        month=month_str,
        total_appointments=total,
        total_revenue=revenue,
        new_clients=new_clients,
        returning_clients=returning,
        questions_total=metrics["questions_total"],
        questions_answered=metrics["questions_answered"],
        clients_with_bookings=metrics["clients_with_bookings"],
        clients_with_cancellations=metrics["clients_with_cancellations"],
        cancellation_rate=metrics["cancellation_rate"],
        visited_not_booked=metrics["visited_not_booked"],
        # RPT-3
        visited_clients=visited_clients,
        conversion_rate=conversion_rate,
    )
    async with sm() as session:
        session.add(report)
        await session.commit()

    return report


async def generate_and_send_monthly(
    db_cfg: DatabaseConfig,
    bot: BotRegistry,
    year: int,
    month: int,
) -> str | None:
    report = await _aggregate_and_save(db_cfg, bot, year, month)
    if report is None:
        return None

    text = _format_report(report, bot.bot_id)
    ok = await send_telegram(
        decrypt_token(bot.token_encrypted), bot.owner_telegram_id, text
    )
    if ok:
        logger.info("Monthly report sent to %s for %s", bot.bot_id, report.month)
        try:
            sm = get_sessionmaker(db_cfg)
            presek = await _format_monthly_presek(sm, bot.bot_id, year, month)
            if presek:
                presek_ok = await send_telegram(
                    decrypt_token(bot.token_encrypted),
                    bot.owner_telegram_id,
                    presek,
                )
                if not presek_ok:
                    logger.warning(
                        "Failed to send monthly questions presek to %s", bot.bot_id
                    )
        except Exception:
            logger.exception("Monthly questions presek failed")
        return report.month
    logger.warning("Failed to send monthly report to %s", bot.bot_id)
    return None


async def monthly_report_loop(app) -> None:
    while True:
        try:
            await asyncio.sleep(CHECK_INTERVAL)
            db_cfg: DatabaseConfig | None = app.get("db_cfg")
            if not db_cfg:
                continue

            now = datetime.now(timezone.utc)
            if now.day != 1:
                continue

            prev_month = now.month - 1 or 12
            prev_year = now.year if now.month > 1 else now.year - 1

            sm = get_sessionmaker(db_cfg)
            async with sm() as session:
                bots = await session.execute(
                    select(BotRegistry).where(
                        BotRegistry.is_active.is_(True),
                    )
                )
                for bot in bots.scalars().all():
                    await generate_and_send_monthly(db_cfg, bot, prev_year, prev_month)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Monthly report check failed")
