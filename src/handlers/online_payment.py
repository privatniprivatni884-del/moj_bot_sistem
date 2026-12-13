from __future__ import annotations

import logging

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.models.child import Owner

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


async def handle_online_payment_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    cfg = load_config(context.bot_data.get("_bot_id", "config"))

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Gre\u0161ka: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner = result.scalar_one_or_none()
        if not owner:
            await update.message.reply_text("Gre\u0161ka: vlasnik nije prona\u0111en.")
            return

        args = context.args
        if not args:
            status = "UKLJU\u010cENO" if owner.accepts_online_payment else "ISKLJU\u010cENO"
            await update.message.reply_text(
                f"Online pla\u0107anje: {status}\n\nKoristi: /online_placanje on|off"
            )
            return

        if args[0].lower() == "on":
            owner.accepts_online_payment = True
            await session.commit()
            await update.message.reply_text("Online pla\u0107anje je uklju\u010deno.")
        elif args[0].lower() == "off":
            owner.accepts_online_payment = False
            await session.commit()
            await update.message.reply_text("Online pla\u0107anje je isklju\u010deno.")
        else:
            await update.message.reply_text("Koristi: /online_placanje on|off")


def _should_show_payment(owner: Owner, service_price: float) -> bool:
    return bool(owner.accepts_online_payment) and service_price > 0


async def show_payment_option(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    owner: Owner,
    service_price: float,
) -> None:
    if not _should_show_payment(owner, service_price):
        return

    keyboard = [
        [
            InlineKeyboardButton(_label("pay_yes"), callback_data="pay:yes"),
            InlineKeyboardButton(_label("pay_no"), callback_data="pay:no"),
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    query = update.callback_query
    if query:
        await query.edit_message_text(
            "\u017delite li da platite online?",
            reply_markup=reply_markup,
        )


async def handle_payment_choice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()

    choice = query.data
    if choice == "pay:yes":
        await query.edit_message_text(
            "Online pla\u0107anje dolazi uskoro. Va\u0161 termin je rezervisan.\n\n"
            "Bi\u0107ete obave\u0161teni \u010dim funkcija postane dostupna."
        )
        if context.user_data is not None:
            context.user_data["_payment_intent"] = "pending"
        from src.services.feature_request import log_feature_request

        try:
            sm = context.bot_data.get("_sessionmaker")
            bot_id = context.bot_data.get("_bot_id", "config")
            cfg = load_config(bot_id)
            if sm and cfg:
                await log_feature_request(
                    sm=sm,
                    owner_telegram_id=cfg.bot.owner_id,
                    request_type="online_payment_intent",
                    description="Klijent je \u017eeleo da plati online",
                    bot_id=bot_id,
                )
        except Exception:
            logger.warning("Failed to log payment feature request", exc_info=True)
    else:
        if context.user_data is not None:
            context.user_data["_payment_intent"] = None

    from src.handlers.booking import _confirm_booking

    await _confirm_booking(update, context)
