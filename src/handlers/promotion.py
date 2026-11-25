from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import delete, select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes

from src.config import load_config
from src.models.child import Owner, Promotion, PromotionService, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


async def _get_active_promotions(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    on_date: date | None = None,
) -> list[Promotion]:
    if not sm:
        return []
    day = on_date or date.today()
    async with sm() as session:
        result = await session.execute(
            select(Promotion)
            .where(
                Promotion.owner_id == owner_id,
                Promotion.is_active.is_(True),
                Promotion.start_date <= day,
                Promotion.end_date >= day,
            )
            .order_by(Promotion.end_date)
        )
        return list(result.scalars().all())


def _compute_promo_price(price: float, discount_type: str, discount_value: float) -> float:
    if discount_type == "percent":
        return round(price * (1 - discount_value / 100.0), 2)
    if discount_type == "amount":
        return max(0.0, round(price - discount_value, 2))
    if discount_type == "fixed_price":
        return round(discount_value, 2)
    return price


async def _get_promo_price_for_service(
    sm,
    owner_id: int,
    service_id: int,
    service_price: float,
    on_date: date | None = None,
) -> float | None:
    if not sm:
        return None
    promos = await _get_active_promotions(sm, owner_id, on_date=on_date)
    if not promos:
        return None
    async with sm() as session:
        promo_ids = [p.id for p in promos]
        result = await session.execute(
            select(PromotionService.promotion_id).where(
                PromotionService.promotion_id.in_(promo_ids),
                PromotionService.service_id == service_id,
            )
        )
        matched_ids = {row[0] for row in result.all()}
    if not matched_ids:
        return None
    promo = next(p for p in promos if p.id in matched_ids)
    return _compute_promo_price(service_price, promo.discount_type, promo.discount_value)


async def _get_owner_db_id(sm: async_sessionmaker[AsyncSession], owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


async def cmd_remove_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_user:
        return
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    if not context.args:
        async with sm() as session:
            result = await session.execute(
                select(Promotion).where(Promotion.owner_id == owner_id).order_by(Promotion.start_date)
            )
            promos = result.scalars().all()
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

    async with sm() as session:
        result = await session.execute(
            select(Promotion).where(Promotion.id == promo_id, Promotion.owner_id == owner_id)
        )
        promo = result.scalar_one_or_none()
        if not promo:
            await update.message.reply_text(f"Promocija #{promo_id} nije pronadjena.")
            return
        await session.execute(
            delete(PromotionService).where(PromotionService.promotion_id == promo.id)
        )
        await session.delete(promo)
        await session.commit()

    await update.message.reply_text(f"Promocija #{promo_id} obrisana.")


def _promo_state(context: ContextTypes.DEFAULT_TYPE) -> dict:
    if not context.user_data:
        return {}
    return context.user_data.setdefault("promo", {})


def _promo_discount_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(_label("promo_percent"), callback_data="promo_discount:percent")],
        [InlineKeyboardButton(_label("promo_amount"), callback_data="promo_discount:amount")],
        [InlineKeyboardButton(_label("promo_fixed_price"), callback_data="promo_discount:fixed_price")],
        [InlineKeyboardButton(_label("back"), callback_data="promo_discount:back")],
        [InlineKeyboardButton(_label("cancel_action"), callback_data="promo_discount:cancel")],
    ]
    return InlineKeyboardMarkup(buttons)


async def _render_discount_type(query, context) -> None:
    await query.edit_message_text("Izaberite vrstu umanjenja:", reply_markup=_promo_discount_keyboard())


async def cmd_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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
    state = _promo_state(context)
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
    if not context.user_data:
        return
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        if update.callback_query:
            await update.callback_query.edit_message_text("Promocija otkazana.")
        context.user_data.pop("promo", None)
        return
    state = _promo_state(context)
    state["start_date"] = result[0]
    state["end_date"] = result[-1]
    if update.callback_query:
        await _render_discount_type(update.callback_query, context)


async def handle_promo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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
            if context.user_data:
                context.user_data.pop("promo", None)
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
        state = _promo_state(context)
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
        state = _promo_state(context)
        state.pop("discount_value", None)
        await _render_discount_type(query, context)
        return

    if data == "promo_svc_done":
        await query.answer()
        state = _promo_state(context)
        service_ids = state.get("service_ids", [])
        if not service_ids:
            await query.answer("Izaberite bar jednu uslugu.")
            return
        await _confirm_promotion(query, context, state)
        return

    if data.startswith("promo_svc:"):
        await query.answer()
        svc_id = int(data.split(":")[1])
        state = _promo_state(context)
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
        await query.edit_message_text("Promocija otkazana.")
        return

    if data == "promo_final_back":
        await query.answer()
        state = _promo_state(context)
        await _render_service_picker(query, context, state)
        return


async def _send_reply(reply_target, text: str, reply_markup=None) -> None:
    if hasattr(reply_target, "edit_message_text"):
        await reply_target.edit_message_text(text, reply_markup=reply_markup)
    else:
        await reply_target.reply_text(text, reply_markup=reply_markup)


async def _render_service_picker(reply_target, context, state) -> None:
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await _send_reply(reply_target, "Greška: baza nije dostupna.")
        return
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await _send_reply(reply_target, "Greška: vlasnik nije pronađen.")
            return
        result = await session.execute(
            select(Service).where(Service.owner_id == owner_obj.id, Service.is_active)
        )
        services = result.scalars().all()
    selected = set(state.get("service_ids", []))
    buttons = []
    for s in services:
        mark = "✅ " if s.id in selected else ""
        buttons.append(
            [InlineKeyboardButton(f"{mark}{s.name}", callback_data=f"promo_svc:{s.id}")]
        )
    buttons.append([InlineKeyboardButton(_label("apply"), callback_data="promo_svc_done")])
    buttons.append([InlineKeyboardButton(_label("back"), callback_data="promo_svc:back")])
    buttons.append(
        [InlineKeyboardButton(_label("cancel_action"), callback_data="promo_discount:cancel")]
    )
    text = "Izaberite usluge za promociju:"
    await _send_reply(reply_target, text, reply_markup=InlineKeyboardMarkup(buttons))


async def _confirm_promotion(query, context, state) -> None:
    start_s = state["start_date"].strftime("%d.%m.%Y")
    end_s = state["end_date"].strftime("%d.%m.%Y")
    d_type = state["discount_type"]
    value = state.get("discount_value", 0)
    buttons = [
        [InlineKeyboardButton(_label("confirm"), callback_data="promo_final_confirm")],
        [InlineKeyboardButton(_label("back"), callback_data="promo_final_back")],
        [InlineKeyboardButton(_label("cancel_action"), callback_data="promo_final_cancel")],
    ]
    await query.edit_message_text(
        f"📢 Promocija:\n"
        f"Naslov: {state['title']}\n"
        f"Period: {start_s} — {end_s}\n"
        f"Umanjenje: {d_type} ({value})\n"
        f"Usluge: {len(state.get('service_ids', []))}",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def _save_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    state = _promo_state(context)
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return
        promo = Promotion(
            owner_id=owner_obj.id,
            title=state.get("title", ""),
            description="",
            start_date=state.get("start_date"),
            end_date=state.get("end_date"),
            discount_type=state.get("discount_type", ""),
            discount_value=float(state.get("discount_value", 0)),
            is_active=True,
        )
        session.add(promo)
        await session.flush()
        for svc_id in state.get("service_ids", []):
            session.add(PromotionService(promotion_id=promo.id, service_id=svc_id))
        await session.commit()
    if context.user_data:
        context.user_data.pop("promo", None)
    start_date = state.get('start_date')
    end_date = state.get('end_date')
    start_str = start_date.strftime('%d.%m.%Y') if start_date else '?'
    end_str = end_date.strftime('%d.%m.%Y') if end_date else '?'
    await query.edit_message_text(
        f"✅ Promocija sačuvana:\n{state.get('title', '')}\n"
        f"Period: {start_str} — {end_str}"
    )


# Prijem vrednosti umanjenja putem tekst poruke; poziva se iz guidance_text_handler
async def _handle_promo_value_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not update.message or not update.message.text:
        return False
    state = _promo_state(context)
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
