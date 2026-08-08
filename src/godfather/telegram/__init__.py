from __future__ import annotations

from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    filters,
)

from src.godfather.telegram.confirm import (
    CONFIRM_PROPAGATE,
    CONFIRM_TOGGLE,
    cmd_cancel,
    cmd_propagiraj_confirm,
    cmd_propagiraj_start,
    cmd_toggle_father_confirm,
    cmd_toggle_father_start,
)
from src.godfather.telegram.pagination import pagination_callback


def register_handlers(application) -> None:
    from src.commands.registry import registry
    from src.commands.wiring import register_commands

    register_commands(application, "godfather")
    application.add_handler(
        CallbackQueryHandler(pagination_callback, pattern=r"^(fathers|features):\d+$")
    )

    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler(registry.names("toggle_father"), cmd_toggle_father_start)],
            states={
                CONFIRM_TOGGLE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_toggle_father_confirm)
                ]
            },
            fallbacks=[CommandHandler(registry.names("cancel"), cmd_cancel)],
        )
    )
    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler(registry.names("propagate"), cmd_propagiraj_start)],
            states={
                CONFIRM_PROPAGATE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_propagiraj_confirm)
                ]
            },
            fallbacks=[CommandHandler(registry.names("cancel"), cmd_cancel)],
        )
    )
