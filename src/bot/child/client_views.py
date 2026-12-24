from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

import src.bot.child as _child
from src.bot.child.ui_labels import BUTTON_LABELS, close_markup
from src.models.child import Appointment

DAY_NAMES_REVERSE = {0: "pon", 1: "uto", 2: "sre", 3: "čet", 4: "pet", 5: "sub", 6: "ned"}


async def show_client_info(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
    cfg = _child.load_config(bot_id)
    lines = ["ℹ️ Informacije o salonu:", ""]
    if cfg.bot.location:
        lines.append(f"📍 Adresa: {cfg.bot.location}")
    phone = ""
    sm = context.bot_data.get("_sessionmaker")
    if sm:
        from src.models.child import Owner

        async with sm() as session:
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if owner_obj:
                phone = owner_obj.phone or ""
    if phone:
        lines.append(f"📞 Telefon: {phone}")
    if cfg.bot.schedule:
        lines.append("🕒 Radno vreme:")
        for sch in cfg.bot.schedule:
            day = DAY_NAMES_REVERSE.get(sch.day_of_week, str(sch.day_of_week))
            lines.append(f"  {day}: {sch.start_time} — {sch.end_time}")
    else:
        lines.append("🕒 Radno vreme: po dogovoru")
    if update.message is None:
        return
    await update.message.reply_text("\n".join(lines), reply_markup=close_markup())


async def show_my_appointments_view(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    if update.message is None:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.client_telegram_id == user.id)
            .where(Appointment.status == "confirmed")
            .where(Appointment.appointment_date >= date.today())
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await update.message.reply_text("Nemate zakazanih termina.", reply_markup=close_markup())
        return
    today = date.today()
    lines = ["📅 Vaši termini:", ""]
    buttons = []
    current_label = None
    for a in apts:
        if a.appointment_date == today:
            label = f"📅 Danas ({a.appointment_date.strftime('%d.%m.%Y')}):"
        elif a.appointment_date == today + timedelta(days=1):
            label = f"📅 Sutra ({a.appointment_date.strftime('%d.%m.%Y')}):"
        else:
            label = f"🗓 {a.appointment_date.strftime('%d.%m.%Y')}:"
        if label != current_label:
            lines.append(label)
            current_label = label
        lines.append(
            f"  • {a.start_time.strftime('%H:%M')} — {a.client_name or 'Vi'}"
        )
        buttons.append(
            [
                InlineKeyboardButton(
                    f"✏️ {a.start_time.strftime('%H:%M')}", callback_data=f"client_edit:{a.id}"
                ),
                InlineKeyboardButton(
                    "🔄 Zakaži ponovo", callback_data=f"rebook:{a.id}"
                ),
            ]
        )
    buttons.append(
        [InlineKeyboardButton(BUTTON_LABELS["close"]["sr"], callback_data="sub:close")]
    )
    if update.message is None:
        return
    await update.message.reply_text(
        "\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons)
    )


async def show_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
    cfg = _child.load_config(bot_id)
    if update.message is None:
        return
    if not cfg.bot.services:
        await update.message.reply_text(
            "Trenutno nema dostupnih usluga.", reply_markup=close_markup()
        )
        return
    from src.services.currency import format_price

    lines = ["Dostupne usluge:"]
    for s in cfg.bot.services:
        price_s = f" ({await format_price(s.price, cfg)})" if s.price else ""
        lines.append(f"• {s.name} — {s.duration_minutes}min{price_s}")
    lines.append("")
    sm = context.bot_data.get("_sessionmaker")
    promo_lines = []
    if sm:
        from src.handlers.promotion import _get_active_promotions

        try:
            from src.models.child import Owner

            async with sm() as session:
                owner = await session.execute(
                    select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
                )
                owner_obj = owner.scalar_one_or_none()
                if owner_obj:
                    promos = await _get_active_promotions(sm, owner_obj.id)
                    for p in promos:
                        promo_lines.append(f"🎁 {p.title or p.description or 'Akcija'}")
        except Exception:
            promo_lines = []
    if promo_lines:
        lines.append("🎁 Aktuelne akcije:")
        lines.extend(f"  {x}" for x in promo_lines)
    if update.message is None:
        return
    await update.message.reply_text("\n".join(lines), reply_markup=close_markup())
