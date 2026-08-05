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
from src.godfather.telegram.handlers import (
    cmd_alert,
    cmd_analytics,
    cmd_dashboard,
    cmd_father,
    cmd_reports,
    cmd_start,
    cmd_template,
    cmd_templates,
)
from src.godfather.telegram.pagination import (
    cmd_fathers,
    cmd_features,
    pagination_callback,
)


def register_handlers(application) -> None:
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("dashboard", cmd_dashboard))
    application.add_handler(CommandHandler("fathers", cmd_fathers))
    application.add_handler(CommandHandler("father", cmd_father))
    application.add_handler(CommandHandler("reports", cmd_reports))
    application.add_handler(CommandHandler("analytics", cmd_analytics))
    application.add_handler(CommandHandler("features", cmd_features))
    application.add_handler(CommandHandler("templates", cmd_templates))
    application.add_handler(CommandHandler("template", cmd_template))
    application.add_handler(CommandHandler("alert", cmd_alert))
    application.add_handler(
        CallbackQueryHandler(pagination_callback, pattern=r"^(fathers|features):\d+$")
    )

    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler("toggle_father", cmd_toggle_father_start)],
            states={
                CONFIRM_TOGGLE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_toggle_father_confirm)
                ]
            },
            fallbacks=[CommandHandler("cancel", cmd_cancel)],
        )
    )
    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler("propagiraj", cmd_propagiraj_start)],
            states={
                CONFIRM_PROPAGATE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_propagiraj_confirm)
                ]
            },
            fallbacks=[CommandHandler("cancel", cmd_cancel)],
        )
    )
