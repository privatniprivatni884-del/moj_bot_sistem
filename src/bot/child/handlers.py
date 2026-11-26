from __future__ import annotations

"""Backward compatibility wrapper for src.bot.child.handlers.

This module re-exports all public API from the new handlers package.
"""

from src.bot.child.handlers import (  # noqa: F401,F403
    MENU_HANDLERS,
    SCOPE_KEY,
    _activate_employee_invite,
    _get_scope,
    _maybe_start_onboarding,
    _menu_action,
    _owner_is_worker,
    _send_client_visit_event,
    _store_scope,
    build_role_keyboard,
    handle_owner_submenu_callback,
    health,
    on_menu_text,
    on_start_wizard_click,
    resolve_role,
    send_event_to_father,
    send_language_keyboard,
    show_owner_appointments,
    start,
    _owner_commands_text,
    _show_owner_section,
)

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