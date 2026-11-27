"""Guidance Owner module - Owner onboarding wizard handlers."""

from src.handlers.guidance_owner.handlers import (
    start_owner_wizard,
    handle_wizard_input,
    cmd_setup,
)
from src.handlers.guidance_owner.steps import (
    wizard_add_service,
    wizard_apply_template,
    wizard_ask_employees,
    wizard_add_employee,
    wizard_set_hours,
    wizard_ask_locations,
    wizard_add_location,
    wizard_next_step,
    wizard_done,
)

# Backward compatibility aliases (private functions from original module)
_wizard_add_service = wizard_add_service
_wizard_apply_template = wizard_apply_template
_wizard_ask_employees = wizard_ask_employees
_wizard_add_employee = wizard_add_employee
_wizard_set_hours = wizard_set_hours
_wizard_ask_locations = wizard_ask_locations
_wizard_add_location = wizard_add_location
_wizard_next_step = wizard_next_step
_wizard_done = wizard_done

__all__ = [
    # Public API
    "start_owner_wizard",
    "handle_wizard_input",
    "cmd_setup",
    # Step handlers (public names)
    "wizard_add_service",
    "wizard_apply_template",
    "wizard_ask_employees",
    "wizard_add_employee",
    "wizard_set_hours",
    "wizard_ask_locations",
    "wizard_add_location",
    "wizard_next_step",
    "wizard_done",
    # Backward compatibility (private names)
    "_wizard_add_service",
    "_wizard_apply_template",
    "_wizard_ask_employees",
    "_wizard_add_employee",
    "_wizard_set_hours",
    "_wizard_ask_locations",
    "_wizard_add_location",
    "_wizard_next_step",
    "_wizard_done",
]