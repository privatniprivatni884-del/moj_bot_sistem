"""Keyboards for owner guidance flows."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup


def get_wizard_welcome_keyboard(templates: list[str]) -> ReplyKeyboardMarkup:
    """Keyboard for template selection step."""
    if not templates:
        return ReplyKeyboardMarkup([["ne"]], resize_keyboard=True, one_time_keyboard=True)

    # Create rows with max 2 templates per row
    keyboard = []
    for i in range(0, len(templates), 2):
        row = templates[i : i + 2]
        keyboard.append(row)
    keyboard.append(["ne"])
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True, one_time_keyboard=True)


def get_yes_no_keyboard() -> ReplyKeyboardMarkup:
    """Standard yes/no keyboard."""
    return ReplyKeyboardMarkup([["da", "ne"]], resize_keyboard=True, one_time_keyboard=True)


def get_done_keyboard() -> ReplyKeyboardMarkup:
    """Keyboard with just 'gotovo' button."""
    return ReplyKeyboardMarkup([["gotovo"]], resize_keyboard=True, one_time_keyboard=True)


def get_service_input_keyboard() -> ReplyKeyboardMarkup:
    """Keyboard for service input step."""
    return ReplyKeyboardMarkup([["gotovo"]], resize_keyboard=True, one_time_keyboard=True)


def get_employee_input_keyboard() -> ReplyKeyboardMarkup:
    """Keyboard for employee input step."""
    return ReplyKeyboardMarkup([["gotovo"]], resize_keyboard=True, one_time_keyboard=True)


def get_hours_input_keyboard() -> ReplyKeyboardMarkup:
    """Keyboard for hours input step."""
    return ReplyKeyboardMarkup([["gotovo"]], resize_keyboard=True, one_time_keyboard=True)


def get_location_input_keyboard() -> ReplyKeyboardMarkup:
    """Keyboard for location input step."""
    return ReplyKeyboardMarkup([["gotovo"]], resize_keyboard=True, one_time_keyboard=True)