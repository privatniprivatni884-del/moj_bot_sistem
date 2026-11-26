from __future__ import annotations

# Backward compatibility wrapper - delegates to new modular structure
# This file preserves the original import paths while the actual implementation
# has been split into src/handlers/promotion/{handlers,services,keyboards,states}.py

from src.handlers.promotion import (  # noqa: F401,F403
    PromoState,
    clear_promo_state,
    cmd_promotion,
    cmd_remove_promotion,
    compute_promo_price,
    confirmation_keyboard,
    create_promotion,
    delete_promotion,
    get_active_promotions,
    get_active_services_for_owner,
    get_owner_db_id,
    get_promo_price_for_service,
    get_promo_state,
    handle_promo_callback,
    handle_promo_value_message,
    list_promotions,
    promo_discount_keyboard,
    promotion_callback_handler,
    service_picker_keyboard,
    _compute_promo_price,
    _get_active_promotions,
    _get_owner_db_id,
    _get_promo_price_for_service,
    _pick_promo_period,
    _save_promotion,
)