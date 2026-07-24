from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.config import load_config
from src.services.reporter import generate_daily_report

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

logger = logging.getLogger(__name__)


async def cmd_daily_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not user or user.id != cfg.bot.owner_id:
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm: async_sessionmaker | None = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    bot_id = context.bot_data.get("_bot_id", "config")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    result = await generate_daily_report(sm, owner_id)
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
    )


daily_report_handler = CommandHandler("dnevni_izvestaj", cmd_daily_report)
