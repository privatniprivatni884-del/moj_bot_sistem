from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from src.services.guidance import start_guidance
from src.templates import list_templates
from src.handlers.guidance_owner.steps import (
    wizard_add_employee,
    wizard_add_location,
    wizard_add_service,
    wizard_apply_template,
    wizard_ask_employees,
    wizard_ask_locations,
    wizard_next_step,
    wizard_set_hours,
)

logger = logging.getLogger(__name__)


async def start_owner_wizard(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Start the owner onboarding wizard."""
    if context.user_data is None:
        return
    start_guidance(context, "owner", "wizard", "welcome")
    msg = update.message or update.effective_message
    if msg is None:
        logger.warning(
            "start_owner_wizard: update nema poruku (update_id=%s)", update.update_id
        )
        return
    templates = list_templates()
    if templates:
        await msg.reply_text(
            "Dobrodošli! Želite li da učitate šablon delatnosti?\n"
            f"Dostupni: {', '.join(templates)}\n"
            "Pošaljite naziv šablona ili napišite *ne* za ručno podešavanje."
        )
        guidance = context.user_data.get("guidance")
        if guidance:
            guidance.step = "ask_template"
            guidance.data["templates"] = templates
        return
    await msg.reply_text(
        "Dobrodošli! Prvo da dodamo usluge koje nudite.\n"
        "Pošaljite uslugu u formatu: Ime Trajanje Cena\n"
        "Primer: Šišanje 30 800\n"
        "Kad završite, napišite *gotovo*."
    )
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.step = "add_service"
        guidance.data["services"] = []


async def handle_wizard_input(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle user input during the wizard flow."""
    if context.user_data is None:
        return False
    session = context.user_data.get("guidance")
    if not session or not session.active or session.flow != "wizard":
        return False
    if not update.message or not update.message.text:
        return False
    text = update.message.text.strip().lower()

    if text == "gotovo" or text == "/gotovo":
        return await wizard_next_step(update, context)

    step = session.step
    if step == "ask_template":
        return await wizard_apply_template(update, context)
    if step == "add_service":
        return await wizard_add_service(update, context)
    elif step == "ask_employees":
        return await wizard_ask_employees(update, context)
    elif step == "add_employee":
        return await wizard_add_employee(update, context)
    elif step == "set_hours":
        return await wizard_set_hours(update, context)
    elif step == "ask_locations":
        return await wizard_ask_locations(update, context)
    elif step == "add_location":
        return await wizard_add_location(update, context)
    return False


async def cmd_setup(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /setup command for owner."""
    if context.user_data is None:
        return
    session = context.user_data.get("guidance")
    if session and session.active:
        from src.services.guidance import end_guidance
        end_guidance(context)

    await start_owner_wizard(update, context)