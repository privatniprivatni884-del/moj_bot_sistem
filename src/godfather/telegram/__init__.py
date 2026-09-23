from __future__ import annotations

from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    filters,
)

from src.godfather.telegram.confirm import (
    ASK_CREATE_BOT_ID,
    ASK_CREATE_HOSTING,
    ASK_CREATE_OWNER,
    ASK_CREATE_TEMPLATE,
    ASK_CREATE_TOKEN,
    ASK_PUBLISH_BOT_ID,
    ASK_PUBLISH_EMPLOYEES,
    ASK_PUBLISH_OWNER,
    ASK_PUBLISH_TEMPLATE,
    CONFIRM_CREATE,
    CONFIRM_PROPAGATE,
    CONFIRM_PUBLISH,
    CONFIRM_TOGGLE,
    cmd_cancel,
    cmd_kreiraj_bot_bot_id,
    cmd_kreiraj_bot_confirm,
    cmd_kreiraj_bot_hosting,
    cmd_kreiraj_bot_owner,
    cmd_kreiraj_bot_start,
    cmd_kreiraj_bot_template,
    cmd_kreiraj_bot_token,
    cmd_propagiraj_confirm,
    cmd_propagiraj_start,
    cmd_publikuj_profil_bot_id,
    cmd_publikuj_profil_confirm,
    cmd_publikuj_profil_employees,
    cmd_publikuj_profil_owner,
    cmd_publikuj_profil_start,
    cmd_publikuj_profil_template,
    cmd_toggle_father_confirm,
    cmd_toggle_father_start,
)
from src.godfather.telegram.kb_review import (
    EDIT_PATTERN,
    PAGE_PATTERN,
    REVIEW_PATTERN,
    cmd_kb_review,
    kb_review_callback,
    kb_review_edit_handler,
    kb_review_edit_text_handler,
)
from src.godfather.telegram.pagination import pagination_callback
from src.godfather.telegram.proposal_callbacks import (
    gap_approve_handler,
    gap_edit_handler,
    gap_edit_text_handler,
    gap_reject_handler,
)


def register_handlers(application) -> None:
    from src.commands.registry import registry
    from src.commands.wiring import register_commands
    from src.godfather.telegram.handlers import cb_reports_csv

    register_commands(application, "godfather")
    application.add_handler(
        CallbackQueryHandler(pagination_callback, pattern=r"^(fathers|features):\d+$")
    )

    application.add_handler(
        CallbackQueryHandler(cb_reports_csv, pattern=r"^rep_csv:(\d+)$")
    )

    application.add_handler(
        CallbackQueryHandler(gap_approve_handler, pattern=r"^gap_approve:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(gap_edit_handler, pattern=r"^gap_edit:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(gap_reject_handler, pattern=r"^gap_reject:\d+$")
    )

    application.add_handler(
        CallbackQueryHandler(kb_review_callback, pattern=REVIEW_PATTERN)
    )
    application.add_handler(
        CallbackQueryHandler(kb_review_callback, pattern=PAGE_PATTERN)
    )
    application.add_handler(
        CallbackQueryHandler(kb_review_edit_handler, pattern=EDIT_PATTERN)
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
    application.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler(registry.names("create_bot"), cmd_kreiraj_bot_start)],
            states={
                ASK_CREATE_TEMPLATE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_kreiraj_bot_template)
                ],
                ASK_CREATE_BOT_ID: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_kreiraj_bot_bot_id)
                ],
                ASK_CREATE_OWNER: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_kreiraj_bot_owner)
                ],
                ASK_CREATE_TOKEN: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_kreiraj_bot_token)
                ],
                ASK_CREATE_HOSTING: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_kreiraj_bot_hosting)
                ],
                CONFIRM_CREATE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_kreiraj_bot_confirm)
                ],
            },
            fallbacks=[CommandHandler(registry.names("cancel"), cmd_cancel)],
        )
    )
    application.add_handler(
        ConversationHandler(
            entry_points=[
                CommandHandler(registry.names("publish_profile"), cmd_publikuj_profil_start)
            ],
            states={
                ASK_PUBLISH_BOT_ID: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_publikuj_profil_bot_id)
                ],
                ASK_PUBLISH_TEMPLATE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_publikuj_profil_template)
                ],
                ASK_PUBLISH_OWNER: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_publikuj_profil_owner)
                ],
                ASK_PUBLISH_EMPLOYEES: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_publikuj_profil_employees)
                ],
                CONFIRM_PUBLISH: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, cmd_publikuj_profil_confirm)
                ],
            },
            fallbacks=[CommandHandler(registry.names("cancel"), cmd_cancel)],
        )
    )

    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, kb_review_edit_text_handler)
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, gap_edit_text_handler)
    )

    if getattr(application, "bot_data", {}).get("kb_review_enabled", True):
        application.add_handler(CommandHandler(registry.names("kb_review"), cmd_kb_review))
