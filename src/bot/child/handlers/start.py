from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

import src.bot.child as _child
from src.bot.child.utils import (
    _get_scope,
    _store_scope,
    build_role_keyboard,
    _owner_is_worker,
)
from src.bot.child.handlers.onboarding import _maybe_start_onboarding
from src.bot.child.handlers.events import _activate_employee_invite
from src.shared.types import get_user_language
from src.models.child import Owner

logger = __import__("logging").getLogger(__name__)


def _resolve_role(update, context):
    """Lazy import of resolve_role to allow patching in tests."""
    from src.bot.child.handlers import resolve_role as _resolve_role
    return _resolve_role(update, context)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = _child.load_config(context.bot_data.get("_bot_id", "config"))
    owner_id = context.bot_data.get("_owner_id") or cfg.bot.owner_id
    scope = _get_scope(update, owner_id)
    _store_scope(context, scope)

    if context.args and context.args[0].startswith("zaposleni_"):
        code = context.args[0][len("zaposleni_") :]
        await _activate_employee_invite(update, context, code)

    role = await _resolve_role(update, context)

    lang = get_user_language(context)
    user = update.effective_user
    name = user.first_name if user else ""

    if role == "owner":
        # Check if onboarding is already complete
        sm = context.bot_data.get("_sessionmaker")
        owner_db_id = context.bot_data.get("_owner_db_id")
        onboarding_complete = False
        if sm and owner_db_id:
            async with sm() as session:
                result = await session.execute(
                    select(Owner).where(Owner.id == owner_db_id)
                )
                owner_obj = result.scalar_one_or_none()
                if owner_obj:
                    onboarding_complete = owner_obj.onboarding_complete

        if onboarding_complete:
            # Onboarding done - show owner menu keyboard
            welcome_text = f"Dobrodošli {name}! 👋"
            await update.message.reply_text(
                welcome_text, reply_markup=build_role_keyboard(lang, "owner")
            )
        else:
            # Onboarding not done - show wizard start button
            welcome_text = (
                f"Dobrodošli {name}! 👋\n\n"
                "Ovaj bot vam pomaže da upravljate zakazivanjem, zaposlenima i klijentima.\n"
                "Kliknite dugme ispod da počnete podešavanje."
            )
            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("🚀 Počni podešavanje", callback_data="start_wizard")
            ]])
            await update.message.reply_text(welcome_text, reply_markup=keyboard)

        await _maybe_start_onboarding(update, context)
    elif role == "employee":
        welcome_text = (
            f"Dobrodošli {name}! 👷\n\n"
            "Kao zaposleni možete:\n"
            "• Pregledati svoje termine za danas\n"
            "• Videti ceo nedeljni raspored\n"
            "• Otkazati/premeštati termine"
        )
        await update.message.reply_text(welcome_text, reply_markup=build_role_keyboard(lang, "employee"))
    else:
        try:
            from src.bot.child.handlers.events import _send_client_visit_event
            await _send_client_visit_event(update, context)
        except Exception:
            logger.exception("client_visit event failed")
        if role == "client":
            welcome_text = (
                f"Dobrodošli {name}! 🙋\n\n"
                "Možete:\n"
                "• Zakazati novi termin\n"
                "• Pregledati svoje buduće termine\n"
                "• Otkazati postojeći termin"
            )
            from src.handlers.guidance import _append_promotions_text

            welcome_text = await _append_promotions_text(context, welcome_text, role)
            await update.message.reply_text(welcome_text, reply_markup=build_role_keyboard(lang, "client"))
        else:
            text = "Dobrodošli! Izaberite opciju:"
            await update.message.reply_text(text, reply_markup=build_role_keyboard(lang, role))