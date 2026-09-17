from __future__ import annotations

from src.commands.child_specs_business import CHILD_BUSINESS_COMMANDS
from src.commands.child_specs_clients import CHILD_CLIENTS_COMMANDS
from src.commands.child_specs_import import CHILD_IMPORT_COMMANDS
from src.commands.child_specs_promo import CHILD_PROMO_COMMANDS
from src.commands.child_specs_reports import CHILD_REPORTS_COMMANDS
from src.commands.child_specs_schedule import CHILD_SCHEDULE_COMMANDS
from src.commands.child_specs_system import CHILD_SYSTEM_COMMANDS
from src.commands.registry import CommandSpec

CHILD_COMMANDS: list[CommandSpec] = (
    CHILD_SYSTEM_COMMANDS
    + CHILD_BUSINESS_COMMANDS
    + CHILD_PROMO_COMMANDS
    + CHILD_REPORTS_COMMANDS
    + CHILD_CLIENTS_COMMANDS
    + CHILD_SCHEDULE_COMMANDS
    + CHILD_IMPORT_COMMANDS
)
