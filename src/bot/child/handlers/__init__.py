from __future__ import annotations

"""Child bot handlers package.

This package contains the split modules from the original handlers.py:
- commands: command handlers (/start, /help, health, etc.)
- callbacks: callback query handlers
- services: business logic functions
- states: FSM state definitions (reserved for future use)
"""

from src.bot.child.handlers._shared import resolve_role
from src.bot.child.handlers.callbacks import (
    handle_owner_submenu_callback,
    on_start_wizard_click,
)
from src.bot.child.handlers.commands import (
    health,
    on_menu_text,
    send_language_keyboard,
    show_owner_appointments,
    start,
)
from src.bot.child.handlers.services import (
    _activate_employee_invite,
    _maybe_start_onboarding,
    _send_client_visit_event,
)
from src.bot.child.owner_views import _owner_commands_text, _show_owner_section
from src.bot.child.utils import (
    MENU_HANDLERS,
    SCOPE_KEY,
    _get_scope,
    _menu_action,
    _owner_is_worker,
    _store_scope,
    build_role_keyboard,
)
from src.services.registry_client import send_event_to_father

# Re-exports for backward compatibility
__all__ = [
    "MENU_HANDLERS",
    "SCOPE_KEY",
    "_menu_action",
    "_get_scope",
    "_store_scope",
    "_maybe_start_onboarding",
    "on_start_wizard_click",
    "health",
    "send_language_keyboard",
    "start",
    "show_owner_appointments",
    "handle_owner_submenu_callback",
    "on_menu_text",
    "_owner_commands_text",
    "_show_owner_section",
    "build_role_keyboard",
    "_owner_is_worker",
    "_activate_employee_invite",
    "_send_client_visit_event",
    "resolve_role",
    "send_event_to_father",
]
