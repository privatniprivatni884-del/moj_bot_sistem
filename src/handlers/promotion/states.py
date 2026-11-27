from __future__ import annotations

from telegram.ext import ContextTypes


def get_promo_state(context: ContextTypes.DEFAULT_TYPE) -> dict:
    """Get or create the promotion state dictionary in user_data."""
    return context.user_data.setdefault("promo", {})


def get_label(key: str) -> str:
    """Get localized button label."""
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]