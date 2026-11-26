"""Message and callback handlers for owner guidance flows."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from src.services.guidance import end_guidance, start_guidance
from src.templates import list_templates

from . import keyboards, services, states
from .wizard_steps import (
    _handle_add_employee_done,
    _handle_employees_response,
    _handle_locations_response,
    _save_hours_and_ask_locations,
    _save_services_and_ask_employees,
    _wizard_add_employee,
    _wizard_add_location,
    _wizard_add_service,
    _wizard_apply_template,
    _wizard_done,
    _wizard_next_step,
    _wizard_set_hours,
)

logger = logging.getLogger(__name__)

# Re-export for backward compatibility
from .keyboards import (
    get_done_keyboard,
    get_employee_input_keyboard,
    get_hours_input_keyboard,
    get_location_input_keyboard,
    get_service_input_keyboard,
    get_wizard_welcome_keyboard,
    get_yes_no_keyboard,
)
from .services import (
    apply_template_to_config,
    convert_price_to_base,
    get_owner_from_config,
    mark_onboarding_complete,
    save_employee_to_db,
    save_hours_to_db,
    save_location_to_db,
    save_services_to_db,
    validate_hours_input,
    validate_service_input,
)
from .states import GuidanceFlow, GuidanceRole, WizardStep


async def start_owner_wizard(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    templates: list[str] | None = None,
) -> None:
    """Start the owner onboarding wizard."""
    if context.user_data is None:
        return
    start_guidance(context, states.GuidanceRole.OWNER, states.GuidanceFlow.WIZARD, "welcome")
    msg = update.message or update.effective_message
    if msg is None:
        logger.warning(
            "start_owner_wizard: update nema poruku (update_id=%s)", update.update_id
        )
        return

    if templates is None:
        templates = list_templates()
    if templates:
        await msg.reply_text(
            "Dobrodošli! Želite li da učitate šablon delatnosti?\n"
            f"Dostupni: {', '.join(templates)}\n"
            "Pošaljite naziv šablona ili napišite *ne* za ručno podešavanje.",
            reply_markup=keyboards.get_wizard_welcome_keyboard(templates),
        )
        guidance = context.user_data.get("guidance")
        if guidance:
            guidance.step = WizardStep.ASK_TEMPLATE
            guidance.data["templates"] = templates
        return

    await msg.reply_text(
        "Dobrodošli! Prvo da dodamo usluge koje nudite.\n"
        "Pošaljite uslugu u formatu: Ime Trajanje Cena\n"
        "Primer: Šišanje 30 800\n"
        "Kad završite, napišite *gotovo*.",
        reply_markup=keyboards.get_service_input_keyboard(),
    )
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.step = WizardStep.ADD_SERVICE
        guidance.data["services"] = []


async def handle_wizard_input(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Route wizard input to appropriate step handler."""
    if context.user_data is None:
        return False
    session = context.user_data.get("guidance")
    if not session or not session.active or session.flow != GuidanceFlow.WIZARD:
        return False
    if not update.message or not update.message.text:
        return False
    text = update.message.text.strip().lower()

    if text in ("gotovo", "/gotovo"):
        return await _wizard_next_step(update, context)

    step = session.step
    if step == WizardStep.ASK_TEMPLATE:
        return await _wizard_apply_template(update, context)
    if step == WizardStep.ADD_SERVICE:
        return await _wizard_add_service(update, context)
    elif step == WizardStep.ASK_EMPLOYEES:
        return await _handle_employees_response(update, context)
    elif step == WizardStep.ADD_EMPLOYEE:
        return await _wizard_add_employee(update, context)
    elif step == WizardStep.SET_HOURS:
        return await _wizard_set_hours(update, context)
    elif step == WizardStep.ASK_LOCATIONS:
        return await _handle_locations_response(update, context)
    elif step == WizardStep.ADD_LOCATION:
        return await _wizard_add_location(update, context)
    return False


async def cmd_setup(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    templates: list[str] | None = None,
) -> None:
    """Handle /setup command - start or restart owner wizard."""
    if context.user_data is None:
        return
    session = context.user_data.get("guidance")
    if session and session.active:
        end_guidance(context)

    await start_owner_wizard(update, context, templates=templates)