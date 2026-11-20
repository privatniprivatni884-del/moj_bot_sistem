"""Shared types used across commands, handlers, and other modules.

This module contains shared type definitions to break circular imports
between commands, handlers, and other modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from telegram.ext import ContextTypes

# ============================================================================
# Language types
# ============================================================================

SUPPORTED_LANGUAGES: list[str] = ["sr", "en"]
DEFAULT_LANGUAGE = "sr"

_LANG_NAMES = {"sr": "srpski", "en": "engleski"}


def get_user_language(context: ContextTypes.DEFAULT_TYPE) -> str:
    ud = context.user_data or {}
    lang = ud.get("lang")
    return lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


class Language(str, Enum):
    """Supported languages."""
    SR = "sr"
    EN = "en"


# ============================================================================
# Command types
# ============================================================================

class CommandType(str, Enum):
    """Command category/type."""
    ADMIN = "admin"
    USER = "user"
    SYSTEM = "system"
    SETTINGS = "settings"
    BOOKING = "booking"
    REPORTS = "reports"
    CLIENTS = "clients"
    SERVICES = "services"
    SCHEDULE = "schedule"
    PROMOTIONS = "promotions"
    EMPLOYEES = "employees"
    INVENTORY = "inventory"
    ANALYTICS = "analytics"
    SETTINGS_BOT = "bot_settings"


@dataclass
class CommandSpecBase:
    """Base command specification without handler (to avoid circular imports).

    The handler field is added in the full CommandSpec in commands.registry.
    """
    id: str
    bot: str
    names: dict[str, str]
    aliases: list[str] = field(default_factory=list)
    owner_only: bool = False
    category: str = "sistem"
    help: dict[str, str] = field(default_factory=dict)
    hidden: bool = False
    conversation: bool = False
    params: list[dict] = field(default_factory=list)
    command_type: CommandType = CommandType.SYSTEM


# Type alias for handler function (defined here to avoid circular imports)
CommandHandler = Callable[..., Any]

# ============================================================================
# Language constants
# ============================================================================

SUPPORTED_LANGUAGES: list[str] = ["sr", "en"]
DEFAULT_LANGUAGE = "sr"

_LANG_NAMES = {"sr": "srpski", "en": "engleski"}


def get_language_name(code: str) -> str:
    """Get display name for language code."""
    return _LANG_NAMES.get(code, code)


_LANG_NAMES = {"sr": "srpski", "en": "engleski"}

# ============================================================================
# Menu types
# ============================================================================

MENU_LABELS: dict[str, dict[str, str]] = {
    "sr": {
        "main": "🏠 Glavni meni",
        "services": "🛎 Usluge",
        "booking": "📅 Zakazivanje",
        "clients": "👥 Klijenti",
        "schedule": "📅 Raspored",
        "reports": "📊 Izveštaji",
        "settings": "⚙️ Podesavanja",
        "promotions": "🎁 Promocije",
        "employees": "👷 Zaposleni",
        "analytics": "📈 Analitika",
        "help": "❓ Pomoć",
    },
    "en": {
        "main": "🏠 Main Menu",
        "services": "🛎 Services",
        "booking": "📅 Booking",
        "clients": "👥 Clients",
        "schedule": "📅 Schedule",
        "reports": "📊 Reports",
        "settings": "⚙️ Settings",
        "promotions": "🎁 Promotions",
        "employees": "👷 Employees",
        "analytics": "📈 Analytics",
        "help": "❓ Help",
    },
}

MENU_LAYOUT: dict[str, list[list[str]]] = {
    "owner": [
        ["services", "booking"],
        ["clients", "schedule"],
        ["employees", "analytics"],
        ["promotions", "reports"],
        ["settings", "help"],
    ],
    "employee": [
        ["schedule", "booking"],
        ["help"],
    ],
    "client": [
        ["booking", "services"],
        ["help"],
    ],
}

def get_menu_labels(lang: str) -> dict[str, str]:
    """Get menu labels for language."""
    return MENU_LABELS.get(lang, MENU_LABELS["sr"])


def get_menu_layout(role: str) -> list[list[str]]:
    """Get menu layout for role."""
    return MENU_LAYOUT.get(role, MENU_LAYOUT["owner"])


# ============================================================================
# Role types
# ============================================================================

class UserRole(str, Enum):
    """User roles in the system."""
    OWNER = "owner"
    EMPLOYEE = "employee"
    CLIENT = "client"
    ADMIN = "admin"


# ============================================================================
# Bot types
# ============================================================================

class BotType(str, Enum):
    """Types of bots in the system."""
    CHILD = "child"
    FATHER = "father"
    GODFATHER = "godfather"


# ============================================================================
# Re-exports for backward compatibility
# ============================================================================

__all__ = [
    # Language
    "SUPPORTED_LANGUAGES",
    "DEFAULT_LANGUAGE",
    "Language",
    "get_language_name",
    # Command
    "CommandType",
    "CommandSpecBase",
    "CommandHandler",
    # Language constants
    "SUPPORTED_LANGUAGES",
    "DEFAULT_LANGUAGE",
    "get_language_name",
    # Menu
    "MENU_LABELS",
    "MENU_LAYOUT",
    "get_menu_labels",
    "get_menu_layout",
    # Roles
    "UserRole",
    # Bot types
    "BotType",
]
