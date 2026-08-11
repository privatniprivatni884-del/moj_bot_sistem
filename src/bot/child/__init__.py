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
    show_owner_appointments,
    show_owner_reports,
    show_owner_services_menu,
    show_owner_settings,
    start,
)
from src.bot.child.main import build_app, main  # noqa: F401
from src.bot.child.startup import _REMINDER_TASKS, _on_shutdown, _on_startup  # noqa: F401
from src.config import load_config  # noqa: F401
from src.database import get_sessionmaker  # noqa: F401
from src.handlers.booking import show_services_for_booking  # noqa: F401
from src.handlers.cancel import show_my_appointments  # noqa: F401
from src.handlers.guidance import (  # noqa: F401
    show_employee_appointments,
    show_employee_profile,
    show_employee_schedule,
    show_employee_services,
)
from src.services.onboarding import sync_config_to_db  # noqa: F401

logger = logging.getLogger(__name__)

if __name__ == "__main__":
    main()
