from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.config import load_config
from src.services.reporter import generate_daily_report

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker

from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def cmd_daily_report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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
