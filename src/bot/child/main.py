from __future__ import annotations

import sys

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import src.bot.child as _child
from src.handlers.backup_cmd import backup_handler
from src.handlers.blacklist import block_handler, list_blocked_handler, unblock_handler
from src.handlers.booking import booking_callback_handler
from src.handlers.bulk_import import (
    export_handler,
    import_callback_handler,
    import_handler,
    import_log_handler,
    template_csv_handler,
    template_json_handler,
    undo_import_handler,
)
from src.handlers.calendar import route_calendar_callback, route_view_calendar_callback
from src.handlers.cancel import cancel_callback_handler, cancel_handler
from src.handlers.client_commands import (
    client_handler,
    client_search_handler,
    mark_arrival_handler,
    my_clients_handler,
)
from src.handlers.edit import (
    client_accept_callback,
    client_reject_callback,
    edit_cancel_callback,
    edit_change_callback,
    edit_done_callback,
    edit_pick_callback,
    edit_reason_text,
    edit_select_callback,
    edit_submit_callback,
    edit_what_callback,
)
from src.handlers.employee_schedule import schedule_handler
from src.handlers.employee_services import (
    cmd_add_employee_service_handler,
    cmd_link_services_handler,
    employee_service_callback_handler,
)
from src.handlers.employees import (
    add_employee_handler,
    list_employees_handler,
    remove_employee_handler,
)
from src.handlers.fallback import fallback_handler
from src.handlers.guidance import (
    cmd_help,
    guidance_text_handler,
    help_callback_handler,
    help_handler,
)
from src.handlers.guidance_owner import setup_handler
from src.handlers.import_appointments import (
    cmd_appointment_import_log_handler,
    cmd_import_appointments_handler,
    cmd_undo_appointment_import_handler,
    handle_import_appointment_callback_handler,
)
from src.handlers.notify_clients import notify_clients_handler
from src.handlers.online_payment import (
    handle_online_payment_toggle,
    handle_payment_choice,
)
from src.handlers.profile_completeness import profile_completeness_handler
from src.handlers.profile_load import profile_load_handler
from src.handlers.promotion import (
    promotion_callback_handler,
    promotion_handler,
    remove_promotion_handler,
)
from src.handlers.questions import kb_caching_handler, question_reply_handler
from src.handlers.report import daily_report_handler
from src.handlers.schedule_override import (
    delete_override_handler,
    handle_schedule_time_input,
    list_overrides_handler,
    modify_day_handler,
    non_working_day_handler,
    non_working_period_handler,
    working_day_handler,
)
from src.handlers.services import add_service_handler, list_services_handler, remove_service_handler
from src.handlers.unmet_demand import neostvareni_handler, unmet_demand_handler


async def _dispatch_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.handlers.bulk_import import handle_import_file
    from src.handlers.import_appointments import handle_import_appointment_file

    import_mode = context.user_data.get("_import_type", "employees")
    if import_mode == "appointments":
        await handle_import_appointment_file(update, context)
    else:
        await handle_import_file(update, context)


def build_app(bot_id: str) -> Application:
    cfg = _child.load_config(bot_id)
    app = (
        Application.builder()
        .token(cfg.bot.token)
        .connect_timeout(10)
        .read_timeout(15)
        .write_timeout(15)
        .pool_timeout(5)
        .post_init(_child._on_startup)
        .post_shutdown(_child._on_shutdown)
        .build()
    )
    app.bot_data["_bot_id"] = bot_id
    app.add_handler(CommandHandler("start", _child.start))
    app.add_handler(CommandHandler("health", _child.health))
    app.add_handler(block_handler)
    app.add_handler(unblock_handler)
    app.add_handler(list_blocked_handler)
    app.add_handler(cancel_handler)
    app.add_handler(cancel_callback_handler)
    app.add_handler(booking_callback_handler)
    app.add_handler(CommandHandler("online_placanje", handle_online_payment_toggle))
    app.add_handler(CallbackQueryHandler(handle_payment_choice, pattern=r"^pay:(yes|no)$"))
    app.add_handler(MessageHandler(filters.Text(list(_child.MENU_HANDLERS)), _child.on_menu_text))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_schedule_time_input))
    app.add_handler(guidance_text_handler)
    app.add_handler(add_service_handler)
    app.add_handler(list_services_handler)
    app.add_handler(remove_service_handler)
    app.add_handler(client_handler)
    app.add_handler(my_clients_handler)
    app.add_handler(mark_arrival_handler)
    app.add_handler(client_search_handler)
    app.add_handler(daily_report_handler)
    app.add_handler(backup_handler)
    app.add_handler(fallback_handler)
    app.add_handler(unmet_demand_handler)
    app.add_handler(question_reply_handler)
    app.add_handler(kb_caching_handler)
    app.add_handler(neostvareni_handler)
    app.add_handler(add_employee_handler)
    app.add_handler(remove_employee_handler)
    app.add_handler(list_employees_handler)
    app.add_handler(cmd_add_employee_service_handler)
    app.add_handler(cmd_link_services_handler)
    app.add_handler(employee_service_callback_handler)
    app.add_handler(schedule_handler)
    app.add_handler(help_handler)
    app.add_handler(CommandHandler("pomoc", cmd_help))
    app.add_handler(help_callback_handler)
    app.add_handler(setup_handler)
    app.add_handler(profile_completeness_handler)
    app.add_handler(profile_load_handler)
    app.add_handler(notify_clients_handler)
    app.add_handler(promotion_handler)
    app.add_handler(promotion_callback_handler)
    app.add_handler(remove_promotion_handler)
    app.add_handler(non_working_day_handler)
    app.add_handler(CallbackQueryHandler(route_calendar_callback, pattern=r"^cal:"))
    app.add_handler(CallbackQueryHandler(route_view_calendar_callback, pattern=r"^calv:"))
    app.add_handler(non_working_period_handler)
    app.add_handler(working_day_handler)
    app.add_handler(modify_day_handler)
    app.add_handler(list_overrides_handler)
    app.add_handler(delete_override_handler)
    app.add_handler(import_handler)
    app.add_handler(import_callback_handler)
    app.add_handler(MessageHandler(filters.Document.ALL, _dispatch_document))
    app.add_handler(export_handler)
    app.add_handler(template_csv_handler)
    app.add_handler(template_json_handler)
    app.add_handler(import_log_handler)
    app.add_handler(undo_import_handler)
    app.add_handler(cmd_import_appointments_handler)
    app.add_handler(handle_import_appointment_callback_handler)
    app.add_handler(cmd_appointment_import_log_handler)
    app.add_handler(cmd_undo_appointment_import_handler)
    app.add_handler(edit_select_callback)
    app.add_handler(edit_what_callback)
    app.add_handler(edit_change_callback)
    app.add_handler(edit_pick_callback)
    app.add_handler(edit_done_callback)
    app.add_handler(edit_submit_callback)
    app.add_handler(edit_cancel_callback)
    app.add_handler(edit_reason_text)
    app.add_handler(client_accept_callback)
    app.add_handler(client_reject_callback)
    return app


def main(bot_id: str | None = None) -> None:
    if bot_id is None:
        bot_id = sys.argv[1] if len(sys.argv) > 1 else "config"

    from src.logging_config import setup_logging
    setup_logging()

    try:
        app = _child.build_app(bot_id)
        _child.logger.info("Bot %s starting...", bot_id)
        app.run_polling(stop_signals=[])
    except Exception:
        _child.logger.exception("Bot %s failed to start", bot_id)
        raise


if __name__ == "__main__":
    main()
