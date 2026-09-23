"""Retry v2 module: transient vs permanent error classification with exponential backoff."""

from __future__ import annotations

import logging
import os
from datetime import timedelta
from typing import Literal

ErrorClassification = Literal["transient", "permanent"]

logger = logging.getLogger(__name__)


_TRANSIENT_ERROR_TYPES = (
    TimeoutError,
    ConnectionError,
)

_PERMANENT_ERROR_TYPES = (
    ValueError,
    KeyError,
    TypeError,
)


def _get_asyncio_timeout_error() -> type[BaseException] | None:
    try:
        import asyncio
        return asyncio.TimeoutError
    except (ImportError, AttributeError):
        return None


def _get_asyncpg_timeout_errors() -> tuple[type[BaseException], ...]:
    try:
        import asyncpg
        return (
            asyncpg.IdleSessionTimeoutError,
            asyncpg.TransactionTimeoutError,
            asyncpg.IdleInTransactionSessionTimeoutError,
        )
    except (ImportError, AttributeError):
        return ()


_ASYNCIO_TIMEOUT_ERROR = _get_asyncio_timeout_error()
_ASYNCPG_TIMEOUT_ERRORS = _get_asyncpg_timeout_errors()


def classify_error(exc: BaseException) -> ErrorClassification:
    """Classify an exception as transient or permanent.

    Transient errors are retryable (network timeouts, connection issues).
    Permanent errors are not retryable (validation, schema, auth, programming errors).
    """
    if isinstance(exc, _TRANSIENT_ERROR_TYPES):
        return "transient"
    if _ASYNCIO_TIMEOUT_ERROR and isinstance(exc, _ASYNCIO_TIMEOUT_ERROR):
        return "transient"
    if _ASYNCPG_TIMEOUT_ERRORS and isinstance(exc, _ASYNCPG_TIMEOUT_ERRORS):
        return "transient"
    if isinstance(exc, _PERMANENT_ERROR_TYPES):
        return "permanent"
    return "permanent"


def should_retry(classification: ErrorClassification, retry_count: int, max_retries: int) -> bool:
    """Determine if a retry should be attempted."""
    if classification == "permanent":
        return False
    return retry_count < max_retries


def _get_max_retry_count() -> int:
    return int(os.environ.get("PROACTIVE_KB_MAX_RETRIES", "3"))


def log_dead_letter(item_id: int, error_type: str, reason: str) -> None:
    """Emit a machine-readable dead-letter alert when PROACTIVE_KB_DEAD_LETTER_ALERT is truthy."""
    if os.environ.get("PROACTIVE_KB_DEAD_LETTER_ALERT", "false").lower() != "true":
        return
    logger.warning("KB_DEAD_LETTER item_id=%s error_type=%s reason=%s", item_id, error_type, reason)


def _get_max_retry_hours() -> int:
    return int(os.environ.get("PROACTIVE_KB_MAX_RETRY_HOURS", "24"))


def next_retry_delta(
    retry_count: int,
    base_hours: int = 1,
    max_hours: int | None = None,
) -> timedelta:
    """Calculate the next retry delay with exponential backoff.

    Args:
        retry_count: Current retry attempt number (1-based).
        base_hours: Base delay in hours for first retry.
        max_hours: Maximum delay cap in hours. Defaults to PROACTIVE_KB_MAX_RETRY_HOURS env var.

    Returns:
        timedelta for the next retry delay.
    """
    if max_hours is None:
        max_hours = _get_max_retry_hours()
    delay_hours = min(base_hours * (2 ** (retry_count - 1)), max_hours)
    return timedelta(hours=delay_hours)
