"""FSM states for booking flows."""
from __future__ import annotations


class BookingStates:
    """States for the booking conversation flow."""

    SELECTING_SERVICE = "selecting_service"
    SELECTING_EMPLOYEE = "selecting_employee"
    SELECTING_LOCATION = "selecting_location"
    SELECTING_DATE = "selecting_date"
    SELECTING_SLOT = "selecting_slot"
    CONFIRMING = "confirming"


# User data keys used throughout the booking flow
class BookingUserDataKeys:
    """Keys used in context.user_data during booking flow."""

    SELECTED_SERVICE = "selected_service"
    SELECTED_EMPLOYEE_ID = "selected_employee_id"
    SELECTED_EMPLOYEE_NAME = "selected_employee_name"
    SELECTED_LOCATION = "selected_location"
    SELECTED_DATE = "selected_date"
    SELECTED_SLOT = "selected_slot"
    PROMO_PRICE = "promo_price"