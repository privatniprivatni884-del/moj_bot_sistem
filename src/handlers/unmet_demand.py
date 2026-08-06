from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes, MessageHandler, filters

from src.config import load_config
from src.decorators import require_owner
from src.models.child import Owner, UnmetDemand
from src.services.feature_request import log_feature_request

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

FEATURE_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "group_booking",
        "Klijent pokušava da zakaže termin za više osoba",
        re.compile(r"(?:grupa|više\s*osoba|za\s*\d+|zajedno|par|dvoje|troje)", re.IGNORECASE),
    ),
    (
        "reminders",
        "Klijent traži podsetnik ili alarm pre termina",
        re.compile(r"(?:podseti|podsetnik|alarm|setnik|pods[eje]ćanje)", re.IGNORECASE),
    ),
    (
        "online_payment",
        "Klijent pita za online plaćanje ili plaćanje karticom",
        re.compile(r"(?:pl[aćč]anj|kartic|online.*plat|keš|pay|karticom|platit)", re.IGNORECASE),
    ),
    (
        "reschedule",
        "Klijent želi da promeni ili izmeni termin",
        re.compile(
            r"(?:promen[ii]|izmen[ii]|pomer[ii]|drug[ii].*termin|premest[ii])", re.IGNORECASE
        ),
    ),
    (
        "schedule_change",
        "Klijent pita za radno vreme ili vanredne dane",
        re.compile(
            r"(?:radite.*(?:subot|nedelj|vikend)|otvor|radno.*vreme|kad.*radite)", re.IGNORECASE
        ),
    ),
]


async def _detect_feature_request(text: str) -> tuple[str, str] | None:
    for feature_key, description, pattern in FEATURE_PATTERNS:
        if pattern.search(text):
            return feature_key, description
    return None


async def log_unmet_demand(context, user_id: int, text: str) -> None:
    """Log UnmetDemand + detect feature request (shared by fallback handlers)."""
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        return

    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner = result.scalar_one_or_none()
        if not owner:
            return

        demand = UnmetDemand(
            owner_id=owner.id,
            client_telegram_id=user_id,
            client_message=text,
        )
        session.add(demand)
        await session.commit()
        logger.info("Logged UnmetDemand from user %s: %s", user_id, text[:80])

    detected = await _detect_feature_request(text)
    if detected:
        feature_key, description = detected
        await log_feature_request(
            sm,
            cfg.bot.owner_id,
            feature_key,
            f"{description} — poruka: {text[:100]}",
        )


async def handle_unmet_demand(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text:
        return

    user = update.effective_user
    if not user:
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if user.id == cfg.bot.owner_id:
        return

    if not context.bot_data.get("_sessionmaker"):
        return

    text = update.message.text.strip()
    await log_unmet_demand(context, user.id, text)

    await update.message.reply_text(
        "Izvinite, nisam razumeo. Koristite dugmad iz menija za zakazivanje."
    )


unmet_demand_handler = MessageHandler(
    filters.TEXT & ~filters.COMMAND,
    handle_unmet_demand,
)


@require_owner
async def _neostvareni_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: sesija nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(
            select(UnmetDemand).order_by(UnmetDemand.id.desc()).limit(20)
        )
        demands = result.scalars().all()
    if not demands:
        await update.message.reply_text("Nema neostvarenih zahteva.")
        return
    lines = [f"• {d.client_message[:100]}" for d in demands]
    await update.message.reply_text("Poslednji neostvareni zahtevi:\n" + "\n".join(lines))


neostvareni_handler = CommandHandler("neostvareni_zahtevi", _neostvareni_cmd)
