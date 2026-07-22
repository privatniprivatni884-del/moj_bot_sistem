from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from telegram import InputFile, Update
from telegram.ext import CommandHandler, ContextTypes

from src.config import load_config
from src.services.backup import create_backup

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


async def cmd_backup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not user or user.id != cfg.bot.owner_id:
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    await update.message.reply_text("Kreiram backup...")
    try:
        path = create_backup(cfg.database)
    except Exception as e:
        logger.exception("Backup failed")
        await update.message.reply_text(f"Backup nije uspeo: {e}")
        return

    with open(path, "rb") as f:
        await update.message.reply_document(
            document=InputFile(f, filename=path.name),
            caption=f"Backup kreiran: {path.name}",
        )


backup_handler = CommandHandler("backup", cmd_backup)
