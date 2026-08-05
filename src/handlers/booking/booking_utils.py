"""Booking flow utilities."""
from __future__ import annotations

import src.handlers.booking as _booking
from src.services.currency import format_price


async def _show_confirmation(query, context) -> None:
    service = context.user_data["selected_service"]
    slot = context.user_data["selected_slot"]
    loc_name = context.user_data.get("selected_location")
    price = service.price
    promo_price = context.user_data.get("promo_price")
    if promo_price is not None:
        price = promo_price
    cfg = _booking.load_config(context.bot_data.get("_bot_id", "config"))
    price_text = await format_price(price, cfg)
    lines = [
        "Potvrda zakazivanja:",
        "",
        f"Usluga: {service.name}",
        f"Datum: {slot.day.strftime('%d.%m.%Y')}",
        f"Vreme: {slot.start.strftime('%H:%M')} - {slot.end.strftime('%H:%M')}",
        f"Cena: {price_text}",
    ]
    if promo_price is not None and promo_price != service.price:
        saving = await format_price(service.price - promo_price, cfg)
        lines.append(f"🔥 Promo cena (ušteda {saving})")
    if loc_name:
        lines.append(f"Lokacija: {loc_name}")
    from src.handlers.booking.keyboards import _build_confirm_keyboard

    await query.edit_message_text("\n".join(lines), reply_markup=_build_confirm_keyboard())
