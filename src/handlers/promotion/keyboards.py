from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.handlers.promotion.states import get_label


def get_discount_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for selecting discount type."""
    buttons = [
        [InlineKeyboardButton(get_label("promo_percent"), callback_data="promo_discount:percent")],
        [InlineKeyboardButton(get_label("promo_amount"), callback_data="promo_discount:amount")],
        [InlineKeyboardButton(get_label("promo_fixed_price"), callback_data="promo_discount:fixed_price")],
        [InlineKeyboardButton(get_label("back"), callback_data="promo_discount:back")],
        [InlineKeyboardButton(get_label("cancel_action"), callback_data="promo_discount:cancel")],
    ]
    return InlineKeyboardMarkup(buttons)


def get_service_picker_keyboard(
    services: list,
    selected_ids: set[int],
) -> InlineKeyboardMarkup:
    """Keyboard for selecting services for promotion."""
    buttons = []
    for s in services:
        mark = "✅ " if s.id in selected_ids else ""
        buttons.append(
            [InlineKeyboardButton(f"{mark}{s.name}", callback_data=f"promo_svc:{s.id}")]
        )
    buttons.append([InlineKeyboardButton(get_label("apply"), callback_data="promo_svc_done")])
    buttons.append([InlineKeyboardButton(get_label("back"), callback_data="promo_svc:back")])
    buttons.append([InlineKeyboardButton(get_label("cancel_action"), callback_data="promo_discount:cancel")])
    return InlineKeyboardMarkup(buttons)


def get_confirm_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for final promotion confirmation."""
    buttons = [
        [InlineKeyboardButton(get_label("confirm"), callback_data="promo_final_confirm")],
        [InlineKeyboardButton(get_label("back"), callback_data="promo_final_back")],
        [InlineKeyboardButton(get_label("cancel_action"), callback_data="promo_final_cancel")],
    ]
    return InlineKeyboardMarkup(buttons)