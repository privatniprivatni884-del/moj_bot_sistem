"""Error hierarchy for child bot graceful degradation."""

from __future__ import annotations


class ChildBotError(Exception):
    """Base exception for child bot errors."""
    pass


class CriticalError(ChildBotError):
    """Critical errors that should cause the bot to exit (SystemExit(1)).
    
    These are unrecoverable errors that prevent the bot from functioning at all.
    """
    pass


class DegradedError(ChildBotError):
    """Errors that should trigger graceful degradation.
    
    These errors indicate a non-critical feature has failed, but the bot
    can continue running with reduced functionality.
    """
    def __init__(self, feature: str, message: str, original_error: Exception | None = None):
        self.feature = feature
        self.original_error = original_error
        super().__init__(f"Degraded feature '{feature}': {message}")


class DatabaseConnectionError(CriticalError):
    """Failed to connect to database - critical, bot cannot function."""
    pass


class DatabaseSchemaError(CriticalError):
    """Database schema initialization failed - critical."""
    pass


class FatherRegistrationError(DegradedError):
    """Failed to register with father bot - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("father_registration", message, original_error)


class ReminderLoopError(DegradedError):
    """Reminder loop failed to start - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("reminders", message, original_error)


class NoShowLoopError(DegradedError):
    """No-show loop failed to start - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("no_show_loop", message, original_error)


class DailyReportLoopError(DegradedError):
    """Daily report loop failed to start - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("daily_reports", message, original_error)


class QuestionsLoopError(DegradedError):
    """Questions loop failed to start - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("questions_loop", message, original_error)


class EventFlushLoopError(DegradedError):
    """Event flush loop failed to start - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("event_flush", message, original_error)


class HealthServerError(DegradedError):
    """Health server failed to start - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("health_server", message, original_error)


class ConfigLoadError(CriticalError):
    """Failed to load configuration - critical."""
    pass


class OwnerSyncError(DegradedError):
    """Failed to sync owner config to database - degraded mode."""
    def __init__(self, message: str, original_error: Exception | None = None):
        super().__init__("owner_sync", message, original_error)


# Mapping of feature names to their error classes for easy reference
DEGRADED_FEATURE_ERRORS = {
    "father_registration": FatherRegistrationError,
    "reminders": ReminderLoopError,
    "no_show_loop": NoShowLoopError,
    "daily_reports": DailyReportLoopError,
    "questions_loop": QuestionsLoopError,
    "event_flush": EventFlushLoopError,
    "health_server": HealthServerError,
    "owner_sync": OwnerSyncError,
}


def is_critical_error(error: Exception) -> bool:
    """Check if an error is critical (should cause SystemExit)."""
    return isinstance(error, CriticalError)


def is_degraded_error(error: Exception) -> bool:
    """Check if an error is a degraded feature error."""
    return isinstance(error, DegradedError)


def get_degraded_feature_name(error: Exception) -> str | None:
    """Extract the feature name from a DegradedError."""
    if isinstance(error, DegradedError):
        return error.feature
    return None
