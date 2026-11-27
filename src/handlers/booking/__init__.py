from __future__ import annotations

from src.config import load_config  # noqa: F401
from src.handlers.booking.handlers.flow import (  # noqa: F401
    booking_callback_handler,
    handle_booking_callback,
    show_services_for_booking,
)
from src.handlers.booking.services.confirmation import (  # noqa: F401
    _confirm_booking,
    _resolve_promo_price,
)
from src.handlers.booking.booking_notifications import _generate_ics  # noqa: F401
from src.handlers.booking.booking_utils import _show_confirmation  # noqa: F401
from src.handlers.booking.keyboards import (  # noqa: F401
    _back_data,
    _build_confirm_keyboard,
    _build_date_keyboard,
    _build_employee_keyboard,
    _build_location_keyboard,
    _build_service_keyboard,
    _build_slot_keyboard,
)
from src.handlers.booking.queries import (  # noqa: F401
    _assign_any_employee,
    _get_active_services,
    _get_available_slots,
    _get_employee_hours,
    _get_employees_for_service,
    _get_existing_slots,
    _get_locations_for_owner,
    _get_overrides,
    _get_owner,
    _get_service,
    _get_service_by_id,
)
from src.handlers.booking.rebook import handle_rebook_callback  # noqa: F401
from src.services.client_history import update_client_history  # noqa: F401
from src.services.feature_request import log_feature_request  # noqa: F401