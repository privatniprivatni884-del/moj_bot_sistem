"""Booking flow utilities."""
from __future__ import annotations


async def _show_confirmation(query, context) -> None:
    service = context.user_data["selected_service"]
    slot = context.user_data["selected_slot"]
    loc_name = context.user_data.get("selected_location")
    price = service.price
    promo_price = context.user_data.get("promo_price")
    if promo_price is not None:
        price = promo_price
    lines = [
        "Potvrda zakazivanja:",
        "",
        f"Usluga: {service.name}",
        f"Datum: {slot.day.strftime('%d.%m.%Y')}",
        f"Vreme: {slot.start.strftime('%H:%M')} - {slot.end.strftime('%H:%M')}",
        f"Cena: {price} RSD",
    ]
    if promo_price is not None and promo_price != service.price:
        lines.append(f"🔥 Promo cena (ušteda {round(service.price - promo_price, 2)} RSD)")
    if loc_name:
        lines.append(f"Lokacija: {loc_name}")
    from src.handlers.booking.keyboards import _build_confirm_keyboard

    await query.edit_message_text("\n".join(lines), reply_markup=_build_confirm_keyboard())
