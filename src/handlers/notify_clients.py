from __future__ import annotations

import logging

from sqlalchemy import select
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import Owner, UnmetDemand

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def cmd_notify_clients(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    if not context.args:
        await update.message.reply_text("Koristi: /obavesti_klijente <naziv_usluge>")
        return

    service_name = " ".join(context.args).strip().lower()
    notified = 0

    async with sm() as session:
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        result = await session.execute(
            select(UnmetDemand).where(
                UnmetDemand.owner_id == owner_obj.id,
                UnmetDemand.detected_service.ilike(f"%{service_name}%"),
                UnmetDemand.client_telegram_id.isnot(None),
                UnmetDemand.is_notified.is_(False),
            )
        )
        demands = result.scalars().all()

        for demand in demands:
            try:
                await context.bot.send_message(
                    chat_id=demand.client_telegram_id,
                    text=f"Dobra vest! Salon sada nudi {service_name.title()}.\n"
                         f"Zakažite termin: /start",
                )
                demand.is_notified = True
                notified += 1
            except Exception as e:
                logger.warning("Failed to notify client %s: %s", demand.client_telegram_id, e)

        await session.commit()

    if notified == 0:
        await update.message.reply_text("Nema klijenata za obaveštavanje.")
    else:
        await update.message.reply_text(f"Obavešteno {notified} klijenata o usluzi: {service_name}.")


notify_clients_handler = CommandHandler("obavesti_klijente", cmd_notify_clients)
