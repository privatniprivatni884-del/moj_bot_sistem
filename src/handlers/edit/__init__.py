from __future__ import annotations

from telegram.ext import CallbackQueryHandler, MessageHandler, filters

from src.config import load_config  # noqa: F401

from .change import (
    _get_working_hours,
    edit_change_handler,
    edit_pick_handler,
)
from .client import (
    client_accept_handler,
    client_reject_handler,
    owner_accept_handler,
    owner_reject_handler,
)
from .review import (
    edit_done_handler,
    edit_reason_text_handler,
)
from .select import (
    BOT_DATA_PROPOSALS_KEY,
    _get_owner_id,
    _show_what_menu,
    edit_select_handler,
    edit_what_handler,
    handle_client_edit_request,
)
from .submit import (
    _clear_edit_state,
    edit_cancel_handler,
    edit_submit_handler,
)

edit_select_callback = CallbackQueryHandler(edit_select_handler, pattern=r"^edit_sel:\d+$")
edit_what_callback = CallbackQueryHandler(edit_what_handler, pattern=r"^edit_what:\d+$")
edit_change_callback = CallbackQueryHandler(
    edit_change_handler, pattern=r"^edit_(date|svc|emp):\d+$"
)
edit_pick_callback = CallbackQueryHandler(
    edit_pick_handler,
    pattern=r"^edit_(svc_pick|date_pick|slot_pick|emp_pick):\d+.*$",
)
edit_done_callback = CallbackQueryHandler(edit_done_handler, pattern=r"^edit_done:\d+$")
edit_submit_callback = CallbackQueryHandler(edit_submit_handler, pattern=r"^edit_submit:\d+$")
edit_cancel_callback = CallbackQueryHandler(edit_cancel_handler, pattern=r"^edit_cancel:\d+$")
edit_reason_text = MessageHandler(filters.TEXT & ~filters.COMMAND, edit_reason_text_handler)
client_accept_callback = CallbackQueryHandler(
    client_accept_handler, pattern=r"^client_edit_accept:\d+$"
)
client_reject_callback = CallbackQueryHandler(
    client_reject_handler, pattern=r"^client_edit_reject:\d+$"
)
client_edit_callback = CallbackQueryHandler(
    handle_client_edit_request, pattern=r"^client_edit:\d+$"
)
owner_accept_callback = CallbackQueryHandler(
    owner_accept_handler, pattern=r"^owner_edit_accept:\d+$"
)
owner_reject_callback = CallbackQueryHandler(
    owner_reject_handler, pattern=r"^owner_edit_reject:\d+$"
)

__all__ = [
    "BOT_DATA_PROPOSALS_KEY",
    "edit_select_handler",
    "edit_what_handler",
    "edit_change_handler",
    "edit_pick_handler",
    "edit_done_handler",
    "edit_reason_text_handler",
    "edit_submit_handler",
    "edit_cancel_handler",
    "client_accept_handler",
    "client_reject_handler",
    "owner_accept_handler",
    "owner_reject_handler",
    "handle_client_edit_request",
    "edit_select_callback",
    "edit_what_callback",
    "edit_change_callback",
    "edit_pick_callback",
    "edit_done_callback",
    "edit_submit_callback",
    "edit_cancel_callback",
    "edit_reason_text",
    "client_accept_callback",
    "client_reject_callback",
    "client_edit_callback",
    "owner_accept_callback",
    "owner_reject_callback",
    "_get_working_hours",
    "_show_what_menu",
    "_get_owner_id",
    "_clear_edit_state",
]
