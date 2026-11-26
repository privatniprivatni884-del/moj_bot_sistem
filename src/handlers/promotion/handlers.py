from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from telegram import Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.config import load_config
from src.handlers.promotion.keyboards import (
    confirmation_keyboard,
    promo_discount_keyboard,
    service_picker_keyboard,
)
from src.handlers.promotion.services import (
    create_promotion,
    delete_promotion,
    get_active_services_for_owner,
    get_owner_db_id,
    list_promotions,
)
from src.handlers.promotion.states import clear_promo_state, get_promo_state

if TYPE_CHECKING:
    pass

logger = logging.getLogger(__name__)


async def _send_reply(reply_target, text: str, reply_markup=None) -> None:
    """Send reply to either callback query or message."""
    if hasattr(reply_target, "edit_message_text"):
        await reply_target.edit_message_text(text, reply_markup=reply_markup)
    else:
        await reply_target.reply_text(text, reply_markup=reply_markup)


async def _render_discount_type(query, context) -> None:
    """Render discount type selection keyboard."""
    await query.edit_message_text(
        "Izaberite vrstu umanjenja:", reply_markup=promo_discount_keyboard()
    )


async def cmd_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Start promotion creation wizard."""
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return

    if not context.args:
        await update.message.reply_text(
            "Koristi: /promocija <naslov>\nPrimer: /promocija Letnja akcija"
        )
        return

    title = " ".join(context.args)
    state = get_promo_state(context)
    state.clear()
    state["title"] = title

    from src.handlers.calendar import start_calendar

    if context.user_data:
        context.user_data["calendar_action"] = "promo_period"
    await start_calendar(
        update,
        context,
        mode="multi",
        title="Izaberite period promocije (početak i kraj, 2+ dana):",
        min_days=2,
        max_days=365,
    )


async def _pick_promo_period(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle calendar period selection for promotion."""
    if not context.user_data:
        return
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        if update.callback_query:
            await update.callback_query.edit_message_text("Promocija otkazana.")
        clear_promo_state(context)
        return
    state = get_promo_state(context)
    state["start_date"] = result[0]
    state["end_date"] = result[-1]
    if update.callback_query:
        await _render_discount_type(update.callback_query, context)


async def handle_promo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle all promotion-related callback queries."""
    if not update.callback_query:
        return
    query = update.callback_query
    data = query.data
    if not data:
        return

    if data.startswith("promo_discount:"):
        await query.answer()
        d_type = data.split(":")[1]
        if d_type == "cancel":
            clear_promo_state(context)
            await query.edit_message_text("Promocija otkazana.")
            return
        if d_type == "back":
            from src.handlers.calendar import start_calendar

            if context.user_data:
                context.user_data["calendar_action"] = "promo_period"
            await start_calendar(
                update,
                context,
                mode="multi",
                title="Izaberite period promocije (početak i kraj, 2+ dana):",
                min_days=2,
                max_days=365,
            )
            return
        state = get_promo_state(context)
        state["discount_type"] = d_type
        await query.edit_message_text(
            "Unesite vrednost umanjenja (broj):\n"
            "• percent → procenat (npr. 10 = 10% niže)\n"
            "• amount → fiksan iznos (npr. 5 = 5 EUR niže)\n"
            "• fixed_price → nova cena (npr. 12 = 12 EUR)"
        )
        return

    if data == "promo_svc:back":
        await query.answer()
        state = get_promo_state(context)
        state.pop("discount_value", None)
        await _render_discount_type(query, context)
        return

    if data == "promo_svc_done":
        await query.answer()
        state = get_promo_state(context)
        service_ids = state.get("service_ids", [])
        if not service_ids:
            await query.answer("Izaberite bar jednu uslugu.")
            return
        await _confirm_promotion(query, context, state)
        return

    if data.startswith("promo_svc:"):
        await query.answer()
        svc_id = int(data.split(":")[1])
        state = get_promo_state(context)
        ids = state.setdefault("service_ids", [])
        if svc_id in ids:
            ids.remove(svc_id)
        else:
            ids.append(svc_id)
        await _render_service_picker(query, context, state)
        return

    if data == "promo_final_confirm":
        await query.answer()
        await _save_promotion(update, context)
        return

    if data == "promo_final_cancel":
        await query.answer()
        clear_promo_state(context)
        await query.edit_message_text("Promocija otkazana.")
        return

    if data == "promo_final_back":
        await query.answer()
        state = get_promo_state(context)
        await _render_service_picker(query, context, state)
        return


async def _render_service_picker(reply_target, context, state) -> None:
    """Render service selection keyboard."""
    sm = context.bot_data.get("_sessionmaker")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await _send_reply(reply_target, "Greška: baza nije dostupna.")
        return
    services = await get_active_services_for_owner(sm, cfg.bot.owner_id)
    selected = set(state.get("service_ids", []))
    await _send_reply(
        reply_target,
        "Izaberite usluge za promociju:",
        reply_markup=service_picker_keyboard(services, selected),
    )


async def _confirm_promotion(query, context, state) -> None:
    """Show promotion confirmation screen."""
    start_s = state["start_date"].strftime("%d.%m.%Y")
    end_s = state["end_date"].strftime("%d.%m.%Y")
    d_type = state["discount_type"]
    value = state.get("discount_value", 0)
    await query.edit_message_text(
        f"📢 Promocija:\n"
        f"Naslov: {state['title']}\n"
        f"Period: {start_s} — {end_s}\n"
        f"Umanjenje: {d_type} ({value})\n"
        f"Usluge: {len(state.get('service_ids', []))}",
        reply_markup=confirmation_keyboard(),
    )


async def _save_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Save promotion to database."""
    if not update.callback_query:
        return
    query = update.callback_query
    state = get_promo_state(context)
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    owner_id = cfg.bot.owner_id
    try:
        await create_promotion(
            sm=sm,
            owner_id=owner_id,
            title=state.get("title", ""),
            start_date=state.get("start_date"),
            end_date=state.get("end_date"),
            discount_type=state.get("discount_type", ""),
            discount_value=float(state.get("discount_value", 0)),
            service_ids=state.get("service_ids", []),
        )
    except Exception as e:
        logger.exception("Failed to create promotion")
        await query.edit_message_text(f"Greška prilikom čuvanja: {e}")
        return

    clear_promo_state(context)
    start_date = state.get("start_date")
    end_date = state.get("end_date")
    start_str = start_date.strftime("%d.%m.%Y") if start_date else "?"
    end_str = end_date.strftime("%d.%m.%Y") if end_date else "?"
    await query.edit_message_text(
        f"✅ Promocija sačuvana:\n{state.get('title', '')}\n"
        f"Period: {start_str} — {end_str}"
    )


async def cmd_remove_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Remove promotion command handler."""
    if not update.message or not update.effective_user:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    if not context.args:
        promos = await list_promotions(sm, owner_id)
        if not promos:
            await update.message.reply_text("Nema promocija.")
            return
        lines = ["Promocije:", ""]
        for p in promos:
            lines.append(
                f"#{p.id} — {p.title}\n"
                f"   {p.start_date.strftime('%d.%m.%Y')} — {p.end_date.strftime('%d.%m.%Y')}\n"
                f"   /obrisi_promociju {p.id}"
            )
        await update.message.reply_text("\n".join(lines))
        return

    try:
        promo_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID mora biti broj.")
        return

    deleted = await delete_promotion(sm, promo_id, owner_id)
    if deleted:
        await update.message.reply_text(f"Promocija #{promo_id} obrisana.")
    else:
        await update.message.reply_text(f"Promocija #{promo_id} nije pronadjena.")


# Prijem vrednosti umanjenja putem tekst poruke; poziva se iz guidance_text_handler
async def handle_promo_value_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle promo value input from text message."""
    if not update.message or not update.message.text:
        return False
    state = get_promo_state(context)
    if "discount_type" not in state or "discount_value" in state:
        return False
    try:
        value = float(update.message.text.strip().replace(",", "."))
    except (ValueError, TypeError, AttributeError):
        await update.message.reply_text("Unesite broj.")
        return True
    state["discount_value"] = value
    await _render_service_picker(update.message, context, state)
    return True


promotion_callback_handler = CallbackQueryHandler(handle_promo_callback, pattern=r"^promo_")
