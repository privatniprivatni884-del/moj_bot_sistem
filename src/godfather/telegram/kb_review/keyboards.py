"""Keyboard utilities and patterns for KB review."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

REVIEW_PATTERN = r"^kb_review:(approve|reject|requeue|details):(\d+)$"
EDIT_PATTERN = r"^kb_review:edit:(\d+)$"
PAGE_PATTERN = r"^kb_review:page:(\d+)$"

_KB_STATUSES = ("review", "auto_written", "pending", "failed", "all")


def _kb_keyboard(item_id: int, page: int = 1, total_pages: int = 1) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("\u2705 Odobri", callback_data=f"kb_review:approve:{item_id}"),
            InlineKeyboardButton("\u270f\ufe0f Izmeni", callback_data=f"kb_review:edit:{item_id}"),
            InlineKeyboardButton("\u274c Odbaci", callback_data=f"kb_review:reject:{item_id}"),
        ],
        [
            InlineKeyboardButton("\U0001F504 Requeue", callback_data=f"kb_review:requeue:{item_id}"),
            InlineKeyboardButton("\U0001F4CB Detalji", callback_data=f"kb_review:details:{item_id}"),
        ],
    ]
    if total_pages > 1:
        nav = []
        if page > 1:
            nav.append(
                InlineKeyboardButton("\u25c0", callback_data=f"kb_review:page:{page - 1}")
            )
        nav.append(
            InlineKeyboardButton(f"{page}/{total_pages}", callback_data=f"kb_review:page:{page}")
        )
        if page < total_pages:
            nav.append(
                InlineKeyboardButton("\u25b6", callback_data=f"kb_review:page:{page + 1}")
            )
        rows.append(nav)
    return InlineKeyboardMarkup(rows)


__all__ = [
    "REVIEW_PATTERN",
    "EDIT_PATTERN",
    "PAGE_PATTERN",
    "_KB_STATUSES",
    "_kb_keyboard",
]
