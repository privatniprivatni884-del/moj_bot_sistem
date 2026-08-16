from __future__ import annotations

from telegram.ext import ContextTypes


def is_help_enabled(context: ContextTypes.DEFAULT_TYPE) -> bool:
    ud = context.user_data or {}
    return ud.get("help_enabled", True)


def help_suffix(context: ContextTypes.DEFAULT_TYPE, base: str, help_text: str) -> str:
    """Vraća base; ako je pomoć ON, dodaje help_text."""
    if is_help_enabled(context):
        return f"{base}\n{help_text}"
    return base
