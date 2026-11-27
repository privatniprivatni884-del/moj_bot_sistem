from __future__ import annotations

from src.bot.child.utils import (
    SCOPE_KEY,
    MENU_HANDLERS,
    _menu_action,
    _get_scope,
    _store_scope,
    build_role_keyboard,
    _owner_is_worker,
)
from src.services.registry_client import send_event_to_father
from src.bot.child.handlers._common import resolve_role
from src.bot.child.handlers.onboarding import _maybe_start_onboarding, on_start_wizard_click
from src.bot.child.handlers.events import _activate_employee_invite, _send_client_visit_event
from src.bot.child.handlers.start import start
from src.bot.child.handlers.language import send_language_keyboard
from src.bot.child.handlers.health_handler import health
from src.bot.child.handlers.owner_appointments import show_owner_appointments
from src.bot.child.handlers.owner_callbacks import handle_owner_submenu_callback
from src.bot.child.handlers.menu_text import on_menu_text

__all__ = [
    "SCOPE_KEY",
    "MENU_HANDLERS",
    "_menu_action",
    "_get_scope",
    "_store_scope",
    "build_role_keyboard",
    "_owner_is_worker",
    "resolve_role",
    "send_event_to_father",
    "_maybe_start_onboarding",
    "on_start_wizard_click",
    "_activate_employee_invite",
    "_send_client_visit_event",
    "start",
    "send_language_keyboard",
    "health",
    "show_owner_appointments",
    "handle_owner_submenu_callback",
    "on_menu_text",
]