from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from aiohttp import ClientSession
from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import BotRegistry, DailyReport, MonthlyReport

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot"
CHECK_INTERVAL = 3600


def _format_report(report: MonthlyReport, business_name: str) -> str:
    return (
        f"📊 *MESEČNI IZVEŠTAJ* — {business_name}\n"
        f"Period: {report.month}\n\n"
        f"📈 Statistika:\n"
        f"  Ukupno termina: {report.total_appointments}\n"
        f"  Novih klijenata: {report.new_clients}\n"
        f"  Povratnih klijenata: {report.returning_clients}\n\n"
        f"💰 Prihod: {report.total_revenue:.0f} RSD"
    )


async def _aggregate_and_save(db_cfg: DatabaseConfig, bot: BotRegistry, year: int, month: int) -> MonthlyReport | None:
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
            )
            .where(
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

        report = MonthlyReport(
            bot_id=bot.bot_id,
            month=month_str,
            total_appointments=total,
            total_revenue=revenue,
            new_clients=new_clients,
            returning_clients=returning,
        )
        session.add(report)
        await session.commit()

    return report


async def _send_telegram(token: str, owner_id: int, text: str) -> bool:
    url = f"{TELEGRAM_API}{token}/sendMessage"
    try:
        async with ClientSession() as cs:
            async with cs.post(
                url,
                json={"chat_id": owner_id, "text": text, "parse_mode": "Markdown"},
                timeout=10,
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.error("Telegram send failed: %s", body)
                    return False
                return True
    except Exception as exc:
        logger.exception("Telegram API error for owner %s: %s", owner_id, exc)
        return False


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
    ok = await _send_telegram(bot.token_encrypted, bot.owner_telegram_id, text)
    if ok:
        logger.info("Monthly report sent to %s for %s", bot.bot_id, report.month)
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
