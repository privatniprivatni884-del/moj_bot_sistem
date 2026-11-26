"""Godfather Telegram KB Review module.

This package provides the KB review functionality split into:
- handlers: command and callback handlers
- services: business logic
- keyboards: inline keyboard builders
- utils: utility functions
- states: FSM states (placeholder)
"""

from __future__ import annotations

from .handlers import (
    EDIT_PATTERN,
    PAGE_PATTERN,
    REVIEW_PATTERN,
    cmd_kb_review,
    kb_review_callback,
    kb_review_edit_handler,
    kb_review_edit_text_handler,
)
from .services import (
    register_jobs,
    send_digest,
    send_digest_job,
)

__all__ = [
    # Patterns
    "REVIEW_PATTERN",
    "EDIT_PATTERN",
    "PAGE_PATTERN",
    # Handlers
    "cmd_kb_review",
    "kb_review_callback",
    "kb_review_edit_handler",
    "kb_review_edit_text_handler",
    # Services
    "register_jobs",
    "send_digest",
    "send_digest_job",
]
