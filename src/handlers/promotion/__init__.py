from __future__ import annotations

# Re-export all public API from submodules for backward compatibility
from src.handlers.promotion.handlers import (
    _pick_promo_period,
    _save_promotion,
    cmd_promotion,
    cmd_remove_promotion,
    handle_promo_callback,
    handle_promo_value_message,
    promotion_callback_handler,
)
from src.handlers.promotion.keyboards import (
    confirmation_keyboard,
    promo_discount_keyboard,
    service_picker_keyboard,
)
from src.handlers.promotion.services import (
    compute_promo_price,
    create_promotion,
    delete_promotion,
    get_active_promotions,
    get_active_services_for_owner,
    get_owner_db_id,
    get_promo_price_for_service,
    list_promotions,
)
from src.handlers.promotion.services import (
    compute_promo_price as _compute_promo_price,
)

# Legacy private functions that may be imported by tests
from src.handlers.promotion.services import (
    get_active_promotions as _get_active_promotions,
)
from src.handlers.promotion.services import (
    get_owner_db_id as _get_owner_db_id,
)
from src.handlers.promotion.services import (
    get_promo_price_for_service as _get_promo_price_for_service,
)
from src.handlers.promotion.states import (
    PromoState,
    clear_promo_state,
    get_promo_state,
)

__all__ = [
    # Handlers
    "cmd_promotion",
    "cmd_remove_promotion",
    "handle_promo_callback",
    "handle_promo_value_message",
    "promotion_callback_handler",
    "_pick_promo_period",
    "_save_promotion",
    # Keyboards
    "promo_discount_keyboard",
    "service_picker_keyboard",
    "confirmation_keyboard",
    # Services
    "get_active_promotions",
    "compute_promo_price",
    "get_promo_price_for_service",
    "get_owner_db_id",
    "list_promotions",
    "delete_promotion",
    "create_promotion",
    "get_active_services_for_owner",
    # States
    "PromoState",
    "get_promo_state",
    "clear_promo_state",
    # Legacy private (for test compatibility)
    "_get_active_promotions",
    "_compute_promo_price",
    "_get_promo_price_for_service",
    "_get_owner_db_id",
]
