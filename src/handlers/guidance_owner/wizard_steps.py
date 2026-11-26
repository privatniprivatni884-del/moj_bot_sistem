"""Wizard step handlers for owner guidance flows."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from src.services.guidance import end_guidance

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

logger = logging.getLogger(__name__)


async def _wizard_add_service(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle adding a service."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    parsed = validate_service_input(text)
    if not parsed:
        await update.message.reply_text(
            "Neispravan format. Koristite: Ime Trajanje Cena\nPrimer: Šišanje 30 800",
            reply_markup=get_service_input_keyboard(),
        )
        return True
    name, duration, price = parsed

    bot_id = context.bot_data.get("_bot_id", "config")
    base_price = await convert_price_to_base(price, bot_id)

    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("services", []).append(
            {"name": name, "duration": duration, "price": base_price}
        )
    await update.message.reply_text(
        f"Dodato: {name} ({duration}min, {price} RSD)\nPošaljite sledeću uslugu ili *gotovo*.",
        reply_markup=get_service_input_keyboard(),
    )
    return True


async def _wizard_apply_template(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle template selection."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    text = update.message.text.strip().lower()
    if text == "ne":
        session.step = WizardStep.ADD_SERVICE
        session.data["services"] = []
        await update.message.reply_text(
            "U redu, idemo ručno. Prvo usluge.\n"
            "Pošaljite uslugu u formatu: Ime Trajanje Cena\nPrimer: Šišanje 30 800\nKad završite, napišite *gotovo*.",
            reply_markup=get_service_input_keyboard(),
        )
        return True
    name = text
    if name not in session.data.get("templates", []):
        await update.message.reply_text(
            f"Nepoznat šablon: {name}. Dostupni: {', '.join(session.data['templates'])}",
            reply_markup=get_wizard_welcome_keyboard(session.data["templates"]),
        )
        return True

    bot_id = context.bot_data.get("_bot_id", "config")
    sessionmaker = context.bot_data.get("_sessionmaker")
    success = await apply_template_to_config(name, bot_id, sessionmaker)
    if not success:
        await update.message.reply_text(f"Šablon '{name}' nije pronađen.")
        return True

    session.step = WizardStep.ASK_EMPLOYEES
    await update.message.reply_text(
        f"✅ Šablon '{name}' učitan. Sada zaposleni.\nŽelite li da dodate zaposlene? (da/ne)",
        reply_markup=get_yes_no_keyboard(),
    )
    return True


async def _wizard_next_step(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Advance wizard to next step based on current step."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    step = session.step
    data = session.data
    text = update.message.text.strip().lower()

    if step == WizardStep.ADD_SERVICE:
        return await _save_services_and_ask_employees(update, context)
    if step == WizardStep.ASK_EMPLOYEES:
        return await _handle_employees_response(update, context)
    if step == WizardStep.ADD_EMPLOYEE:
        return await _handle_add_employee_done(update, context)
    if step == WizardStep.SET_HOURS:
        return await _save_hours_and_ask_locations(update, context)
    if step == WizardStep.ASK_LOCATIONS:
        return await _handle_locations_response(update, context)
    if step == WizardStep.ADD_LOCATION:
        session.step = WizardStep.DONE
        await _wizard_done(update, context)
        return True

    return False


async def _save_services_and_ask_employees(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Save services to DB and ask about employees."""
    session = context.user_data.get("guidance")
    if not session:
        return False

    sessionmaker = context.bot_data.get("_sessionmaker")
    if sessionmaker and session.data.get("services"):
        bot_id = context.bot_data.get("_bot_id", "config")
        async with sessionmaker() as db_session:
            owner = await get_owner_from_config(db_session, bot_id)
            if owner:
                await save_services_to_db(db_session, owner, session.data["services"])

    session.step = WizardStep.ASK_EMPLOYEES
    await update.message.reply_text(
        "Želite li da dodate zaposlene? (da/ne)", reply_markup=get_yes_no_keyboard()
    )
    return True


async def _handle_employees_response(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle yes/no response for employees (both 'da'/'ne' and 'gotovo')."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    text = update.message.text.strip().lower()
    if text == "da":
        session.step = WizardStep.ADD_EMPLOYEE
        session.data["employees"] = []
        await update.message.reply_text(
            "Ime zaposlenog (ili *gotovo*):", reply_markup=get_employee_input_keyboard()
        )
    else:
        session.step = WizardStep.SET_HOURS
        await update.message.reply_text(
            "Radno vreme (npr. pon 09:00 17:00):", reply_markup=get_hours_input_keyboard()
        )
    return True


async def _wizard_add_employee(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle adding an employee."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    sessionmaker = context.bot_data.get("_sessionmaker")
    if sessionmaker:
        bot_id = context.bot_data.get("_bot_id", "config")
        async with sessionmaker() as db_session:
            owner = await get_owner_from_config(db_session, bot_id)
            if owner:
                await save_employee_to_db(db_session, owner, text)

    if update.message:
        await update.message.reply_text(
            "Ime zaposlenog (ili *gotovo*):", reply_markup=get_employee_input_keyboard()
        )
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("employees", []).append(text)
    return True


async def _handle_add_employee_done(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle completion of employee adding."""
    session = context.user_data.get("guidance")
    if not session:
        return False
    session.step = WizardStep.SET_HOURS
    if update.message:
        await update.message.reply_text(
            "Radno vreme (npr. pon 09:00 17:00):", reply_markup=get_hours_input_keyboard()
        )
    return True


async def _wizard_set_hours(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle setting working hours."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    parsed = validate_hours_input(text)
    if parsed == "format":
        if update.message:
            await update.message.reply_text(
                "Neispravan format. Koristite: dan HH:MM HH:MM\nPrimer: pon 09:00 17:00",
                reply_markup=get_hours_input_keyboard(),
            )
        return True
    if parsed == "day":
        if update.message:
            day = text.split()[0] if text.split() else "?"
            await update.message.reply_text(
                f"Nepoznat dan: {day}.",
                reply_markup=get_hours_input_keyboard(),
            )
        return True
    if parsed == "time":
        if update.message:
            await update.message.reply_text(
                "Neispravno vreme. Koristite HH:MM.",
                reply_markup=get_hours_input_keyboard(),
            )
        return True
    if parsed == "order":
        if update.message:
            await update.message.reply_text(
                "Početno vreme mora biti pre završnog.",
                reply_markup=get_hours_input_keyboard(),
            )
        return True
    if not parsed:
        if update.message:
            await update.message.reply_text(
                "Neispravan format. Koristite: dan HH:MM HH:MM\nPrimer: pon 09:00 17:00",
                reply_markup=get_hours_input_keyboard(),
            )
        return True

    day, start_str, end_str = parsed
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("hours", []).append((day, start_str, end_str))
    if update.message:
        await update.message.reply_text(
            f"Dodato: {day} {start_str}-{end_str}\nJoš jedan ili *gotovo*.",
            reply_markup=get_hours_input_keyboard(),
        )
    return True


async def _save_hours_and_ask_locations(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Save hours to DB and ask about locations."""
    session = context.user_data.get("guidance")
    if not session:
        return False

    sessionmaker = context.bot_data.get("_sessionmaker")
    if sessionmaker and session.data.get("hours"):
        bot_id = context.bot_data.get("_bot_id", "config")
        async with sessionmaker() as db_session:
            owner = await get_owner_from_config(db_session, bot_id)
            if owner:
                await save_hours_to_db(db_session, owner, session.data["hours"])

    session.step = WizardStep.ASK_LOCATIONS
    if update.message:
        await update.message.reply_text(
            "Imate li više lokacija? (da/ne)", reply_markup=get_yes_no_keyboard()
        )
    return True


async def _handle_locations_response(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle yes/no response for locations (both 'da'/'ne' and 'gotovo')."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    session = context.user_data.get("guidance")
    if not session:
        return False
    text = update.message.text.strip().lower()
    if text == "da":
        session.step = WizardStep.ADD_LOCATION
        await update.message.reply_text(
            "Naziv lokacije (ili *gotovo*):", reply_markup=get_location_input_keyboard()
        )
    else:
        session.step = WizardStep.DONE
        await _wizard_done(update, context)
    return True


async def _wizard_add_location(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> bool:
    """Handle adding a location."""
    if context.user_data is None or not update.message or not update.message.text:
        return False
    text = update.message.text.strip()
    guidance = context.user_data.get("guidance")
    if guidance:
        guidance.data.setdefault("locations", []).append(text)
    sessionmaker = context.bot_data.get("_sessionmaker")
    if sessionmaker:
        bot_id = context.bot_data.get("_bot_id", "config")
        async with sessionmaker() as db_session:
            owner = await get_owner_from_config(db_session, bot_id)
            if owner:
                await save_location_to_db(db_session, owner, text)
    await update.message.reply_text(
        "✅ Lokacija dodata.\nJoš jedan ili *gotovo*.",
        reply_markup=get_location_input_keyboard(),
    )
    return True


async def _wizard_done(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Complete the wizard and mark onboarding as done."""
    if not update.message:
        return
    sessionmaker = context.bot_data.get("_sessionmaker")
    bot_id = context.bot_data.get("_bot_id", "config")
    if sessionmaker:
        async with sessionmaker() as db_session:
            owner = await get_owner_from_config(db_session, bot_id)
            if owner:
                await mark_onboarding_complete(db_session, owner, bot_id)

    end_guidance(context)
    from src.bot.child.utils import build_role_keyboard
    from src.commands.types import get_user_language

    lang = get_user_language(context)
    await update.message.reply_text(
        "Sve je podešeno! 🎉", reply_markup=build_role_keyboard(lang, "owner")
    )