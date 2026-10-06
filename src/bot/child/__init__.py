from __future__ import annotations

import asyncio  # noqa: F401 — used by startup.py via _child.asyncio
import logging

from src.bot.child.client_views import (  # noqa: F401
    show_client_info,
    show_my_appointments_view,
    show_services,
)
from src.bot.child.handlers import (  # noqa: F401
    MENU_HANDLERS,
    SCOPE_KEY,
    _get_scope,
    _maybe_start_onboarding,
    _store_scope,
    handle_owner_submenu_callback,
    health,
    on_menu_text,
    on_start_wizard_click,
    show_owner_appointments,
    start,
)
# lazy import avoided circular; main/build_app imported on-demand if needed  # noqa: F401
from src.bot.child.startup import _REMINDER_TASKS, _on_shutdown, _on_startup  # noqa: F401
from src.config import load_config  # noqa: F401
from src.database import get_sessionmaker  # noqa: F401
from src.handlers.booking import show_services_for_booking  # noqa: F401
from src.handlers.cancel import show_my_appointments  # noqa: F401
# Lazy import for guidance functions to avoid circular import
# These are loaded on first access via __getattr__
_guidance_exports = {
    "show_employee_appointments",
    "show_employee_profile",
    "show_employee_schedule",
    "show_employee_services",
}

def __getattr__(name: str):
    if name in _guidance_exports:
        from src.handlers.guidance import (
            show_employee_appointments,
            show_employee_profile,
            show_employee_schedule,
            show_employee_services,
        )
        globals()[name] = locals()[name]
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
from src.services.onboarding import sync_config_to_db  # noqa: F401

logger = logging.getLogger(__name__)

if __name__ == "__main__":
    main()

def build_app(*args, **kwargs):
    from src.bot.child import main as _main
    # _main might be package main; get module
    import src.bot.child.main as _mainmod
    return _mainmod.build_app(*args, **kwargs)


def main(*args, **kwargs):
    import src.bot.child.main as _mainmod
    return _mainmod.main(*args, **kwargs)
