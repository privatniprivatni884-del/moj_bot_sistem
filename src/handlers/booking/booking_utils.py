"""Booking flow utilities."""
from __future__ import annotations


async def _show_confirmation(query, context) -> None:
    service = context.user_data["selected_service"]
    slot = context.user_data["selected_slot"]
    loc_name = context.user_data.get("selected_location")
    lines = [
        "Potvrda zakazivanja:",
        "",
        f"Usluga: {service.name}",
        f"Datum: {slot.day.strftime('%d.%m.%Y')}",
        f"Vreme: {slot.start.strftime('%H:%M')} - {slot.end.strftime('%H:%M')}",
        f"Cena: {service.price}€",
    ]
    if loc_name:
        lines.append(f"Lokacija: {loc_name}")
    from src.handlers.booking.keyboards import _build_confirm_keyboard

    await query.edit_message_text("\n".join(lines), reply_markup=_build_confirm_keyboard())
