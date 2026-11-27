from __future__ import annotations

from telegram.ext import CallbackQueryHandler

# Services
from src.handlers.promotion.services import (
    compute_promo_price,
    delete_promotion,
    get_active_promotions,
    get_owner_and_services,
    get_owner_db_id,
    get_promo_price_for_service,
    list_promotions,
    save_promotion,
)

# Keyboards
from src.handlers.promotion.keyboards import (
    get_confirm_keyboard,
    get_discount_keyboard,
    get_service_picker_keyboard,
)

# States
from src.handlers.promotion.states import get_label, get_promo_state

# Handlers
from src.handlers.promotion.handlers import (
    cmd_promotion,
    cmd_remove_promotion,
    handle_promo_value_message,
    pick_promo_period,
    render_service_picker,
    save_promotion_handler,
    confirm_promotion,
)

# Callbacks
from src.handlers.promotion.callbacks import handle_promo_callback

# Utils
from src.handlers.promotion.utils import render_discount_type, send_reply

# Backward compatibility aliases
_label = get_label
_get_active_promotions = get_active_promotions
_compute_promo_price = compute_promo_price
_get_promo_price_for_service = get_promo_price_for_service
_get_owner_db_id = get_owner_db_id
_promo_state = get_promo_state
_promo_discount_keyboard = get_discount_keyboard
_render_discount_type = render_discount_type
_render_service_picker = render_service_picker
_confirm_promotion = confirm_promotion
_save_promotion = save_promotion_handler
_handle_promo_value_message = handle_promo_value_message
_send_reply = send_reply
_pick_promo_period = pick_promo_period

# Handler exports
promotion_callback_handler = CallbackQueryHandler(handle_promo_callback, pattern=r"^promo_")

__all__ = [
    # Services
    "compute_promo_price",
    "delete_promotion",
    "get_active_promotions",
    "get_owner_and_services",
    "get_owner_db_id",
    "get_promo_price_for_service",
    "list_promotions",
    "save_promotion",
    # Keyboards
    "get_confirm_keyboard",
    "get_discount_keyboard",
    "get_service_picker_keyboard",
    # States
    "get_label",
    "get_promo_state",
    # Handlers
    "cmd_promotion",
    "cmd_remove_promotion",
    "handle_promo_value_message",
    "pick_promo_period",
    "render_service_picker",
    "save_promotion_handler",
    # Callbacks
    "handle_promo_callback",
    # Utils
    "render_discount_type",
    "send_reply",
    # Backward compatibility
    "_label",
    "_get_active_promotions",
    "_compute_promo_price",
    "_get_promo_price_for_service",
    "_get_owner_db_id",
    "_promo_state",
    "_promo_discount_keyboard",
    "_render_discount_type",
    "_render_service_picker",
    "_confirm_promotion",
    "_save_promotion",
    "_handle_promo_value_message",
    "_send_reply",
    "promotion_callback_handler",
]