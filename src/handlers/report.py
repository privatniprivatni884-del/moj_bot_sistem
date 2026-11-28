from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.config import load_config
from src.services.reporter import generate_daily_report, ScheduleDayStat

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def cmd_daily_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm: async_sessionmaker | None = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    bot_id = context.bot_data.get("_bot_id", "config")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    cfg = load_config(bot_id)
    result = await generate_daily_report(sm, owner_id, cfg=cfg)
    if isinstance(result, str):
        await update.message.reply_text(result)
        return

    await update.message.reply_text(result.text)
    from src.services.registry_client import send_report_to_father

    await send_report_to_father(
        bot_id,
        result.total_appointments,
        result.new_clients,
        result.revenue,
        result.no_shows,
        father_api_url=cfg.father.api_url,
    )


async def cmd_statistics(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm: async_sessionmaker | None = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    result = await generate_daily_report(sm, owner_id, cfg=load_config(context.bot_data.get("_bot_id", "config")))
    if isinstance(result, str):
        await update.message.reply_text(result)
        return

    await update.message.reply_text(result.text)

async def cmd_service_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /izvestaj_usluge command - RPT-4 Service level analytics."""
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")

    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    # Parse days parameter
    days = 30
    if context.args:
        try:
            days = int(context.args[0])
            if days > 365:
                days = 365
        except ValueError:
            await update.message.reply_text("Greška: broj dana mora biti ceo broj.")
            return

    from src.services.reporter import generate_service_report
    result = await generate_service_report(sm, owner_id, days=days)

    if not result.items:
        await update.message.reply_text("Nema dostupnih usluga za prikaz.")
        return

    lines = [
        f"📋 Analitika Usluga — poslednjih {result.period_days} dana",
        "",
        "🏆 Top 5 usluga po broju termina:",
    ]
    for i, item in enumerate(result.items[:5], 1):
        lines.append(f"  {i}. {item.name} — {item.appointments_count} termina ({item.appointments_count/result.total_appointments*100:.0f}%)")

    lines.extend(["", "💰 Prihod po usluzi:"])
    for i, item in enumerate(sorted(result.items, key=lambda x: x.revenue, reverse=True)[:5], 1):
        lines.append(f"  {i}. {item.name} — {item.revenue:.0f} {item.currency} ({item.revenue/result.total_revenue*100:.0f}%)" if result.total_revenue > 0 else f"  {i}. {item.name} — {item.revenue:.0f} {item.currency} (0%)")

    lines.extend(["", "📊 Efikasnost:"])
    for item in result.items:
        lines.append(f"  • {item.name} — otkazivanja: {item.cancellation_rate:.1f}%, no-show: {item.no_show_rate:.1f}%")

    await update.message.reply_text("\n".join(lines))


async def cmd_schedule_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /izvestaj_raspored command - RPT-5 Peak hours / day-of-week."""
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")

    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    days = 30
    if context.args:
        try:
            days = int(context.args[0])
            if days > 365:
                days = 365
        except ValueError:
            await update.message.reply_text("Greška: broj dana mora biti ceo broj.")
            return

    from src.services.reporter import generate_schedule_report
    result = await generate_schedule_report(sm, owner_id, days=days)

    if not result.hourly_stats and not result.daily_stats:
        await update.message.reply_text("Nema termina za prikaz u zadatom periodu.")
        return

    lines = [
        f"📅 Raspoređivanje termina — poslednjih {result.period_days} dana",
        "",
        "⏰ Po satima (svi zaposleni):",
    ]
    for stat in result.hourly_stats:
        bar = "█" * int(stat.percentage / 5)  # 5% per block
        lines.append(f"  {stat.hour:02d}:00-{stat.hour+1:02d}:00: {bar} {stat.percentage:.0f}%")

    lines.extend(["", "📅 Po danima nedelje:"])
    for day_stat in result.daily_stats:
        bar = "█" * int(day_stat.percentage / 5)
        lines.append(f"  {day_stat.day_name}: {bar} {day_stat.percentage:.0f}%")

    lines.extend(["", f"💡 {result.recommendation}"])

    await update.message.reply_text("\n".join(lines))


async def cmd_employee_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /izvestaj_zaposleni command - RPT-6 Employee performance."""
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")

    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    days = 30
    if context.args:
        try:
            days = int(context.args[0])
            if days > 365:
                days = 365
        except ValueError:
            await update.message.reply_text("Greška: broj dana mora biti ceo broj.")
            return

    from src.services.reporter import generate_employee_report
    result = await generate_employee_report(sm, owner_id, days=days)

    if not result.items:
        await update.message.reply_text("Nema zaposlenih za prikaz.")
        return

    lines = [
        f"👥 Performanse zaposlenih — poslednjih {result.period_days} dana",
        "",
        "🏆 Top performeri:",
    ]
    for i, item in enumerate(result.items[:5], 1):
        lines.append(f"  {i}. {item.name} — {item.appointments_count} termina, {item.revenue:,.0f} RSD, no-show: {item.no_show_rate:.1f}%")

    lines.extend(["", "⚠️ Pažnja:"])
    for item in result.items:
        if item.no_show_rate > 5.0:
            lines.append(f"  • {item.name} — visok no-show ({item.no_show_rate:.1f}%), preporučeno proveriti potvrde")
        if item.appointments_count < 10:
            lines.append(f"  • {item.name} — niska učestalost ({item.appointments_count} termina)")

    await update.message.reply_text("\n".join(lines))
