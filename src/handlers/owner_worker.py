from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from src.services.owner_settings import get_owner_is_worker, set_owner_is_worker


async def cmd_toggle_owner_worker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    current = await get_owner_is_worker(sm, owner_id)
    new_value = not current
    await set_owner_is_worker(sm, owner_id, new_value)
    context.bot_data["_owner_is_worker"] = new_value
    state = "uključen" if new_value else "isključen"
    await update.message.reply_text(f"Radnički pogled {state}.")
