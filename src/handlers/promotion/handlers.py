from __future__ import annotations

from datetime import date

from telegram import Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.handlers.calendar import start_calendar
from src.handlers.promotion.keyboards import get_service_picker_keyboard
from src.handlers.promotion.states import get_promo_state
from src.handlers.promotion.utils import send_reply


async def cmd_remove_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /obrisi_promociju command."""
    from src.handlers.promotion.services import (
        delete_promotion,
        list_promotions,
    )
    from src.handlers.promotion import handlers as promo_handlers

    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    if not update.effective_user:
        return
    owner_id = await promo_handlers.get_owner_db_id(sm, update.effective_user.id)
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
    if not deleted:
        await update.message.reply_text(f"Promocija #{promo_id} nije pronadjena.")
        return

    await update.message.reply_text(f"Promocija #{promo_id} obrisana.")


async def cmd_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /promocija command to start creating a promotion."""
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

    title = " ".join(context.args) if context.args else ""
    state = get_promo_state(context)
    state.clear()
    state["title"] = title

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


async def pick_promo_period(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle calendar result for promotion period selection."""
    if not update.callback_query:
        return
    if not context.user_data:
        return
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        if update.callback_query and update.callback_query.message:
            await update.callback_query.edit_message_text("Promocija otkazana.")
        if context.user_data:
            context.user_data.pop("promo", None)
        return
    state = get_promo_state(context)
    state["start_date"] = result[0]
    state["end_date"] = result[-1]
    from src.handlers.promotion.utils import render_discount_type

    if update.callback_query:
        await render_discount_type(update.callback_query, context)


async def render_service_picker(reply_target, context: ContextTypes.DEFAULT_TYPE, state: dict) -> None:
    """Render the service picker keyboard."""
    from src.handlers.promotion.services import get_owner_and_services

    if not hasattr(reply_target, 'message') and not hasattr(reply_target, 'edit_message_text') and not hasattr(reply_target, 'reply_text'):
        return
        
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await send_reply(reply_target, "Greška: baza nije dostupna.")
        return

    bot_id = context.bot_data.get("_bot_id", "config")
    cfg = load_config(bot_id)
    owner_obj, services = await get_owner_and_services(sm, bot_id, cfg.bot.owner_id)
    if not owner_obj:
        await send_reply(reply_target, "Greška: vlasnik nije pronađen.")
        return

    selected = set(state.get("service_ids", []))
    await send_reply(
        reply_target,
        "Izaberite usluge za promociju:",
        reply_markup=get_service_picker_keyboard(services, selected),
    )


async def confirm_promotion(query, context: ContextTypes.DEFAULT_TYPE, state: dict) -> None:
    """Show promotion confirmation screen."""
    if not query or not query.message:
        return
    start_s = state["start_date"].strftime("%d.%m.%Y")
    end_s = state["end_date"].strftime("%d.%m.%Y")
    d_type = state["discount_type"]
    value = state.get("discount_value", 0)
    from src.handlers.promotion.keyboards import get_confirm_keyboard

    await query.edit_message_text(
        f"📢 Promocija:\n"
        f"Naslov: {state['title']}\n"
        f"Period: {start_s} — {end_s}\n"
        f"Umanjenje: {d_type} ({value})\n"
        f"Usluge: {len(state.get('service_ids', []))}",
        reply_markup=get_confirm_keyboard(),
    )


async def save_promotion_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Save the promotion to database."""
    from src.handlers.promotion.services import get_owner_and_services, save_promotion

    if not update.callback_query or not update.callback_query.message:
        return
    query = update.callback_query
    state = get_promo_state(context)
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return

    bot_id = context.bot_data.get("_bot_id", "config")
    cfg = load_config(bot_id)
    owner_obj, _ = await get_owner_and_services(sm, bot_id, cfg.bot.owner_id)
    if not owner_obj:
        await query.edit_message_text("Greška: vlasnik nije pronađen.")
        return

    promo = await save_promotion(
        sm=sm,
        owner_id=owner_obj.id,
        title=state["title"],
        start_date=state["start_date"],
        end_date=state["end_date"],
        discount_type=state["discount_type"],
        discount_value=float(state.get("discount_value", 0)),
        service_ids=state.get("service_ids", []),
    )

    if context.user_data:
        context.user_data.pop("promo", None)
    await query.edit_message_text(
        f"✅ Promocija sačuvana:\n{promo.title}\n"
        f"Period: {promo.start_date.strftime('%d.%m.%Y')} — {promo.end_date.strftime('%d.%m.%Y')}"
    )


async def handle_promo_value_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle text message input for discount value. Returns True if handled."""
    if not update.message or not update.message.text:
        return False
    state = get_promo_state(context)
    if "discount_type" not in state or "discount_value" in state:
        return False
    try:
        value = float(update.message.text.strip().replace(",", "."))
    except (ValueError, TypeError):
        await update.message.reply_text("Unesite broj.")
        return True
    state["discount_value"] = value
    await render_service_picker(update.message, context, state)
    return True


# Backward compatibility aliases for tests (wrappers to allow patching)
async def _render_service_picker(*args, **kwargs):
    return await render_service_picker(*args, **kwargs)

async def _save_promotion(*args, **kwargs):
    return await save_promotion_handler(*args, **kwargs)

async def _confirm_promotion(*args, **kwargs):
    return await confirm_promotion(*args, **kwargs)

# Re-export for backward compatibility
from src.handlers.promotion.callbacks import handle_promo_callback
from src.handlers.promotion.services import get_owner_db_id as _get_owner_db_id_impl

# Wrapper for test patching
async def get_owner_db_id(sm, owner_tg_id):
    return await _get_owner_db_id_impl(sm, owner_tg_id)

_get_owner_db_id = get_owner_db_id