from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import ClientHistory, Owner

logger = logging.getLogger(__name__)

SPAM_DAYS = 7


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def cmd_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    if not context.args:
        await update.message.reply_text(
            "Koristi: /promocija <tekst_poruke>\n"
            "Primer: /promocija Akcija! Svi termini -20% ovog vikenda!"
        )
        return

    promo_text = " ".join(context.args)
    context.user_data["pending_promo_text"] = promo_text

    buttons = [
        [InlineKeyboardButton("✅ Da, pošalji", callback_data="promo_confirm")],
        [InlineKeyboardButton("❌ Ne, otkaži", callback_data="promo_cancel")],
    ]
    await update.message.reply_text(
        f"Poslati promociju SVIM klijentima?\n\n"
        f"Poruka: {promo_text}\n\n",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def handle_promo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    if query.data == "promo_cancel":
        context.user_data.pop("pending_promo_text", None)
        await query.edit_message_text("Promocija otkazana.")
        return

    if query.data != "promo_confirm":
        return

    promo_text = context.user_data.pop("pending_promo_text", None)
    if not promo_text:
        await query.edit_message_text("Nema pending promocije.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=SPAM_DAYS)
    sent = 0
    skipped = 0

    async with sm() as session:
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return

        result = await session.execute(
            select(ClientHistory).where(
                ClientHistory.owner_id == owner_obj.id,
                ClientHistory.client_telegram_id.isnot(None),
            )
        )
        clients = result.scalars().all()

        for client in clients:
            if client.last_notified_at and client.last_notified_at > cutoff:
                skipped += 1
                continue
            try:
                await context.bot.send_message(
                    chat_id=client.client_telegram_id,
                    text=f"📢 Promocija:\n\n{promo_text}",
                )
                client.last_notified_at = now
                sent += 1
            except Exception as e:
                logger.warning("Failed to send promo to %s: %s", client.client_telegram_id, e)

        await session.commit()

    msg = f"Promocija poslata {sent} klijenata."
    if skipped:
        msg += f" Preskočeno {skipped} (anti-spam)."
    await query.edit_message_text(msg)


promotion_handler = CommandHandler("promocija", cmd_promotion)
promotion_callback_handler = CallbackQueryHandler(handle_promo_callback, pattern=r"^promo_")
