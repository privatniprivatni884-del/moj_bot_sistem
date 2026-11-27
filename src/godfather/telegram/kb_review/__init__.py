"""Godfather Telegram KB Review module - split into handlers, services, utils, keyboards."""

from .handlers import (
    cmd_kb_review,
    kb_review_callback,
    kb_review_edit_handler,
    kb_review_edit_text_handler,
)
from .keyboards import (
    _KB_STATUSES,
    EDIT_PATTERN,
    PAGE_PATTERN,
    REVIEW_PATTERN,
    _kb_keyboard,
)
from .services import (
    _fetch_review_queue,
    _review_decision,
    _show_details,
    _show_page,
    register_jobs,
    send_digest,
    send_digest_job,
)
from .utils import (
    _digest_text_for,
    _is_owner,
    _parse_kb_review_args,
    _queue_item_dict,
)

__all__ = [
    # handlers
    "cmd_kb_review",
    "kb_review_callback",
    "kb_review_edit_handler",
    "kb_review_edit_text_handler",
    # keyboards
    "EDIT_PATTERN",
    "PAGE_PATTERN",
    "REVIEW_PATTERN",
    "_KB_STATUSES",
    "_kb_keyboard",
    # services
    "register_jobs",
    "send_digest",
    "send_digest_job",
    "_fetch_review_queue",
    "_review_decision",
    "_show_details",
    "_show_page",
    # utils
    "_digest_text_for",
    "_is_owner",
    "_parse_kb_review_args",
    "_queue_item_dict",
]
