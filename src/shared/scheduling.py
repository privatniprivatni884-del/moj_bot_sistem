"""Shared scheduling types and utilities to break circular imports between calendar and schedule_override handlers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time
from enum import Enum
from typing import Any, Optional


class CalendarMode(str, Enum):
    """Calendar interaction modes."""
    SINGLE = "single"
    RANGE = "range"
    WORKING_DAY = "working_day"
    PERIOD = "period"
    OVERRIDE = "override"


class ScheduleOverrideType(str, Enum):
    """Types of schedule overrides."""
    CLOSED = "closed"
    WORKING_HOURS = "working_hours"
    CUSTOM = "custom"


@dataclass
class CalendarState:
    """State for calendar interaction."""
    year: int
    month: int
    selected: set
    mode: CalendarMode = CalendarMode.SINGLE
    expanded: set = None

    def __post_init__(self):
        if self.expanded is None:
            self.expanded = set()


@dataclass
class ScheduleOverrideData:
    """Data for schedule override."""
    date: date
    type: ScheduleOverrideType
    start_time: time | None = None
    end_time: time | None = None
    reason: str = ""
    is_active: bool = True


# Month names for Serbian locale
_MONTHS_SR = [
    "Januar", "Februar", "Mart", "April", "Maj", "Jun",
    "Jul", "Avgust", "Septembar", "Oktobar", "Novembar", "Decembar",
]


def _month_title(year: int, month: int) -> str:
    """Format month title for display."""
    from calendar import month_name
    return f"{_MONTHS_SR[month - 1]} {year}"


def _expanded_selected(cal_state: dict) -> set:
    """Get expanded selected dates from calendar state."""
    from datetime import date, timedelta

    selected = sorted(cal_state.get("selected", []))
    if cal_state.get("mode") == "range" and len(selected) >= 2:
        start, end = selected[0], selected[-1]
        return {start + timedelta(days=i) for i in range((end - start).days + 1)}
    return set(selected)


# Common callback data prefixes
class CalendarCallbacks:
    """Calendar callback data prefixes."""
    NAV = "cal:T:nav"
    PICK = "cal:pick"
    TOGGLE = "cal:toggle"
    MODE = "cal:mode"


class ScheduleOverrideCallbacks:
    """Schedule override callback data prefixes."""
    START = "sov:start"
    REASON = "sov:reason"
    TIME = "sov:time"
    CONFIRM = "sov:confirm"
    LIST = "sov:list"
    DETAIL = "sov:detail"
    EDIT = "sov:edit"
    DELETE = "sov:delete"
    TOGGLE = "sov:toggle"
    PERIOD = "sov:period"
    TEXT_LIST = "sov:text"


# Re-export for backward compatibility
__all__ = [
    "CalendarMode",
    "ScheduleOverrideType",
    "CalendarState",
    "ScheduleOverrideData",
    "_MONTHS_SR",
    "_month_title",
    "_expanded_selected",
    "CalendarCallbacks",
    "ScheduleOverrideCallbacks",
]