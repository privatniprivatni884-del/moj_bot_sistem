"""FSM states for owner guidance flows."""

from enum import Enum


class WizardStep(str, Enum):
    """Steps in the owner onboarding wizard."""

    ASK_TEMPLATE = "ask_template"
    ADD_SERVICE = "add_service"
    ASK_EMPLOYEES = "ask_employees"
    ADD_EMPLOYEE = "add_employee"
    SET_HOURS = "set_hours"
    ASK_LOCATIONS = "ask_locations"
    ADD_LOCATION = "add_location"
    DONE = "done"


class GuidanceFlow(str, Enum):
    """Types of guidance flows."""

    WIZARD = "wizard"


class GuidanceRole(str, Enum):
    """Roles that can have guidance."""

    OWNER = "owner"