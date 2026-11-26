from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.bot.child.ui_labels import BUTTON_LABELS


def _label(key: str) -> str:
    """Get button label in Serbian."""
    return BUTTON_LABELS[key]["sr"]


def promo_discount_keyboard() -> InlineKeyboardMarkup:
    """Keyboard for selecting discount type."""
    buttons = [
        [InlineKeyboardButton(_label("promo_percent"), callback_data="promo_discount:percent")],
        [InlineKeyboardButton(_label("promo_amount"), callback_data="promo_discount:amount")],
        [InlineKeyboardButton(_label("promo_fixed_price"), callback_data="promo_discount:fixed_price")],
        [InlineKeyboardButton(_label("back"), callback_data="promo_discount:back")],
        [InlineKeyboardButton(_label("cancel_action"), callback_data="promo_discount:cancel")],
    ]
    return InlineKeyboardMarkup(buttons)


def service_picker_keyboard(
    services: list,
    selected_ids: set[int],
    back_callback: str = "promo_svc:back",
    cancel_callback: str = "promo_discount:cancel",
) -> InlineKeyboardMarkup:
    """Keyboard for picking services for promotion."""
    buttons = []
    for s in services:
        mark = "✅ " if s.id in selected_ids else ""
        buttons.append([InlineKeyboardButton(f"{mark}{s.name}", callback_data=f"promo_svc:{s.id}")])
    buttons.append([InlineKeyboardButton(_label("apply"), callback_data="promo_svc_done")])
    buttons.append([InlineKeyboardButton(_label("back"), callback_data=back_callback)])
    buttons.append([InlineKeyboardButton(_label("cancel_action"), callback_data=cancel_callback)])
    return InlineKeyboardMarkup(buttons)


def confirmation_keyboard(
    confirm_callback: str = "promo_final_confirm",
    back_callback: str = "promo_final_back",
    cancel_callback: str = "promo_final_cancel",
) -> InlineKeyboardMarkup:
    """Keyboard for final confirmation."""
    buttons = [
        [InlineKeyboardButton(_label("confirm"), callback_data=confirm_callback)],
        [InlineKeyboardButton(_label("back"), callback_data=back_callback)],
        [InlineKeyboardButton(_label("cancel_action"), callback_data=cancel_callback)],
    ]
    return InlineKeyboardMarkup(buttons)
