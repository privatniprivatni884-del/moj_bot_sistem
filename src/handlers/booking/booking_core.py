"""Compatibility layer - re-exports from new modular structure."""
from __future__ import annotations

from src.handlers.booking.handlers.flow import (
    booking_callback_handler,
    handle_booking_callback,
    show_services_for_booking,
)
from src.handlers.booking.services.confirmation import (
    _confirm_booking,
    _resolve_promo_price,
)
from src.handlers.booking.booking_notifications import _send_booking_notifications

__all__ = [
    "booking_callback_handler",
    "handle_booking_callback",
    "show_services_for_booking",
    "_confirm_booking",
    "_resolve_promo_price",
    "_send_booking_notifications",
]