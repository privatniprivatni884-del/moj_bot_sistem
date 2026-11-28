from __future__ import annotations

from telegram import Update
from telegram.ext import ContextTypes

from src.handlers.promotion.handlers import (
    _render_service_picker,
    _save_promotion,
    confirm_promotion,
)
from src.handlers.promotion.states import get_promo_state
from src.handlers.promotion.utils import render_discount_type


async def handle_promo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle all promotion-related callback queries."""
    if not update.callback_query:
        return
    query = update.callback_query
    if not query.data:
        return
    data = query.data

    if data.startswith("promo_discount:"):
        await query.answer()
        d_type = data.split(":")[1]
        if d_type == "cancel":
            if context.user_data:
                context.user_data.pop("promo", None)
            if query.message:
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
        if query.message:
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
        await render_discount_type(query, context)
        return

    if data == "promo_svc_done":
        await query.answer()
        state = get_promo_state(context)
        service_ids = state.get("service_ids", [])
        if not service_ids:
            await query.answer("Izaberite bar jednu uslugu.")
            return
        await confirm_promotion(query, context, state)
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
        if context.user_data:
            context.user_data.pop("promo", None)
        if query.message:
            await query.edit_message_text("Promocija otkazana.")
        return

    if data == "promo_final_back":
        await query.answer()
        state = get_promo_state(context)
        await _render_service_picker(query, context, state)
        return