from __future__ import annotations

import logging
import os
import sys

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import src.bot.child as _child
from src.bot.child.handlers import on_start_wizard_click
from src.config import INFRA_CONFIG_ID
from src.database import bot_schema_name
from src.handlers.appointment_calendar import handle_appointment_calendar_open
from src.handlers.booking import booking_callback_handler, handle_rebook_callback
from src.handlers.bulk_import import import_callback_handler
from src.handlers.calendar import route_calendar_callback, route_view_calendar_callback
from src.handlers.cancel import cancel_callback_handler
from src.handlers.command_wizard import handle_wizard_callback, handle_wizard_text
from src.handlers.edit import (
    client_accept_callback,
    client_edit_callback,
    client_reject_callback,
    edit_cancel_callback,
    edit_change_callback,
    edit_done_callback,
    edit_pick_callback,
    edit_reason_text,
    edit_select_callback,
    edit_submit_callback,
    edit_what_callback,
    owner_accept_callback,
    owner_reject_callback,
)
from src.handlers.employee_services import employee_service_callback_handler
from src.handlers.fallback import fallback_handler
from src.handlers.guidance import guidance_text_handler, help_callback_handler
from src.handlers.guidance_employee_view import handle_edit_profile
from src.handlers.import_appointments import handle_import_appointment_callback_handler
from src.handlers.online_payment import handle_payment_choice
from src.handlers.promotion import promotion_callback_handler
from src.handlers.questions import kb_caching_handler, question_reply_handler
from src.handlers.schedule_override import _schedule_time_guard
from src.handlers.schedule_period import handle_period_confirm_callback

logger = logging.getLogger(__name__)


async def _dispatch_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.handlers.bulk_import import handle_import_file
    from src.handlers.import_appointments import handle_import_appointment_file

    import_mode = context.user_data.get("_import_type", "employees") if context.user_data else "employees"
    if import_mode == "appointments":
        await handle_import_appointment_file(update, context)
    else:
        await handle_import_file(update, context)


def _force_ipv4_enabled() -> bool:
    """`TELEGRAM_FORCE_IPV4` (default `true`); `false/0/no/off` isključuje override."""
    return os.environ.get("TELEGRAM_FORCE_IPV4", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
        "",
    )


def _eager_token_touch(cfg, bot_id: str) -> None:
    """Eager decrypt — fail-fast sa GR-9 hintom umesto dubokog PTB traceback-a."""
    try:
        _ = cfg.bot.token
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit(
            f"Bot token za {bot_id!r} ne može da se dešifruje "
            f"({type(exc).__name__}: {exc}) — proveri BOT_MASTER_KEY; "
            "rotacija tokena: GR-9/runbook"
        ) from exc


def _resolve_startup_token(cfg, bot_id: str) -> None:
    """Prioritet tokena: env > DB > SystemExit (F1.2; spec A3/GR-5).

    F3.5: toml fallback (WARNING grana) je UKLONJEN — env override
    (BOT_TOKEN/BOT_TOKEN_ENCRYPTED) već je primenio load_config (infra put);
    bez env-a pita se DB (father.bot_registry), pa glasan fail ako nigdje.
    """
    if os.environ.get("BOT_TOKEN") or os.environ.get("BOT_TOKEN_ENCRYPTED"):
        _eager_token_touch(cfg, bot_id)
        return

    from src.services.token_resolver import resolve_token_encrypted_sync

    db_token = resolve_token_encrypted_sync(bot_id)
    if db_token:
        cfg.bot.token_encrypted = db_token
    else:
        raise SystemExit(
            f"Bot token nije dostupan za bot_id={bot_id!r} "
            "(env prazan, DB red ne postoji; F3.5: toml fallback uklonjen) — "
            "kreiraj bot preko godfather/create_bot"
        )
    _eager_token_touch(cfg, bot_id)


def build_app(bot_id: str) -> Application:
    from src.commands.spec_data import MENU_LABELS
    from src.commands.wiring import register_commands, register_unknown_command
    from src.persistence import DBPersistence

    # F3.5: bot config živi u DB kešu (puni se u post_init/_on_startup);
    # build_app uzima infra "config" put (token env>DB, transport/db defaulti).
    cfg = _child.load_config(INFRA_CONFIG_ID)
    _resolve_startup_token(cfg, bot_id)

    async def _startup_with_bot_id(app: Application) -> None:
        app.bot_data["_bot_id"] = bot_id
        await _child._on_startup(app)

    import socket

    force_ipv4 = _force_ipv4_enabled()

    # DGR-48: Schema is created in _on_startup (via _setup_db) BEFORE
    # PTB's DBPersistence creates tables at build time, so schema must exist first.
    # Do NOT use asyncio.run() here — it creates a separate event loop that conflicts
    # with run_polling()'s loop, causing "Future attached to a different loop" errors.

    # --- Proxy setup (BOT API) - samo za child botove, zbog blokade api.telegram.org ---
    request_obj = None
    try:
        transport = getattr(cfg, "transport", None)
        if transport is not None:
            proxy_enabled = bool(getattr(transport, "proxy_enabled", False)) or bool(
                getattr(transport, "enabled", False)
            )
            if proxy_enabled:
                proxy_cfg = getattr(transport, "proxy", None)
                if proxy_cfg is not None:
                    ptype = getattr(proxy_cfg, "type", "socks5h").lower()
                    host = getattr(proxy_cfg, "host", "127.0.0.1")
                    port = getattr(proxy_cfg, "port", 1080)
                    user = getattr(proxy_cfg, "username", "") or getattr(proxy_cfg, "user", "")
                    pwd = getattr(proxy_cfg, "password", "") or getattr(proxy_cfg, "pass", "")

                    if ptype in ("socks5", "socks5h"):
                        auth = f"{user}:{pwd}@" if user or pwd else ""
                        proxy_url = (
                            f"socks5://{auth}{host}:{port}"
                            if ptype == "socks5"
                            else f"socks5h://{auth}{host}:{port}"
                        )
                    elif ptype in ("http", "https"):
                        auth = f"{user}:{pwd}@" if user or pwd else ""
                        proxy_url = f"http://{auth}{host}:{port}"
                    else:
                        proxy_url = None

                    if proxy_url:
                        from telegram.request import HTTPXRequest

                        request_obj = HTTPXRequest(proxy=proxy_url)
                        _child.logger.info(
                            "Bot %s using proxy: %s://%s:%s",
                            bot_id,
                            ptype,
                            host,
                            port,
                        )
    except Exception as e:
        _child.logger.warning("Proxy config parse failed, using direct: %s", e)
        request_obj = None
    # --- end proxy ---

    # Configure request object for direct connection with IPv4
    if request_obj is None and force_ipv4:
        try:
            from httpx import AsyncHTTPTransport
            from telegram.request import HTTPXRequest

            transport = AsyncHTTPTransport(local_address='0.0.0.0')
            request_obj = HTTPXRequest(httpx_kwargs={'transport': transport})
            _child.logger.info("Bot %s using IPv4 direct connection", bot_id)
        except Exception as e:
            _child.logger.warning("Failed to configure IPv4 request: %s", e)
            request_obj = None
    elif request_obj is None:
        _child.logger.info(
            "Bot %s IPv4 override disabled (TELEGRAM_FORCE_IPV4=false)", bot_id
        )

    # F3.5: DBPersistence DRŽI bot-šemu konvencije — user_data redovi
    # (persistence_entry) žive u bot šemi, ne u infra "public" (5 redova
    # production user_data ne smiju biti orphans-ovani).
    persistence_db_cfg = cfg.database.model_copy(deep=True)
    persistence_db_cfg.db_schema = bot_schema_name(bot_id)

    app_builder = (
        Application.builder()
        .token(cfg.bot.token)
        .post_init(_startup_with_bot_id)
        .post_shutdown(_child._on_shutdown)
        .persistence(DBPersistence(db_cfg=persistence_db_cfg))
    )
    if request_obj is not None:
        app_builder = app_builder.request(request_obj)
    # Timeouts/socket options not set when custom request is used (PTB 22.8)
    else:
        app_builder = (
            app_builder.connect_timeout(10)
            .read_timeout(15)
            .write_timeout(15)
            .pool_timeout(5)
        )
        if force_ipv4:
            app_builder = app_builder.socket_options(
                [(socket.AF_INET, socket.SOCK_STREAM, 0)]
            )
    app = app_builder.build()

    from src.bot.child.error_handler import error_handler

    app.add_error_handler(error_handler)
    register_commands(app, "child")
    register_unknown_command(app)
    app.add_handler(cancel_callback_handler)
    app.add_handler(booking_callback_handler)
    app.add_handler(CallbackQueryHandler(handle_rebook_callback, pattern=r"^rebook:"))
    app.add_handler(
        CallbackQueryHandler(
            _child.handle_owner_submenu_callback, pattern=r"^sub:"
        )
    )
    app.add_handler(CallbackQueryHandler(handle_payment_choice, pattern=r"^pay:(yes|no)$"))
    app.add_handler(CallbackQueryHandler(handle_wizard_callback, pattern=r"^cmdw:"))
    app.add_handler(
        CallbackQueryHandler(handle_period_confirm_callback, pattern=r"^np_(confirm|cancel)$")
    )
    app.add_handler(CallbackQueryHandler(on_start_wizard_click, pattern=r"^start_wizard$"))
    menu_labels = list({label for labels in MENU_LABELS.values() for label in labels.values()})
    app.add_handler(MessageHandler(filters.Text(menu_labels), _child.on_menu_text))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_wizard_text),
        group=-1,
    )
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, _schedule_time_guard),
        group=-3,
    )
    app.add_handler(guidance_text_handler)
    app.add_handler(fallback_handler, group=1)
    app.add_handler(question_reply_handler)
    app.add_handler(kb_caching_handler)
    app.add_handler(employee_service_callback_handler)
    app.add_handler(CallbackQueryHandler(handle_edit_profile, pattern=r"^edit_profile$"))
    app.add_handler(help_callback_handler)
    app.add_handler(promotion_callback_handler)
    app.add_handler(CallbackQueryHandler(route_calendar_callback, pattern=r"^cal:"))
    app.add_handler(
        CallbackQueryHandler(handle_appointment_calendar_open, pattern=r"^calv_appt:")
    )
    app.add_handler(CallbackQueryHandler(route_view_calendar_callback, pattern=r"^calv:"))
    app.add_handler(import_callback_handler)
    app.add_handler(MessageHandler(filters.Document.ALL, _dispatch_document))
    app.add_handler(handle_import_appointment_callback_handler)
    app.add_handler(edit_select_callback)
    app.add_handler(edit_what_callback)
    app.add_handler(edit_change_callback)
    app.add_handler(edit_pick_callback)
    app.add_handler(edit_done_callback)
    app.add_handler(edit_submit_callback)
    app.add_handler(edit_cancel_callback)
    # Edit reason text runs in its own group BEFORE the catch-all text handlers
    # (schedule time input, guidance, fallback): PTB runs only ONE handler per
    # group, so without this the typed reason is swallowed by handle_schedule_time_input.
    app.add_handler(edit_reason_text, group=-2)
    app.add_handler(client_accept_callback)
    app.add_handler(client_reject_callback)
    app.add_handler(client_edit_callback)
    app.add_handler(owner_accept_callback)
    app.add_handler(owner_reject_callback)
    return app


def main(bot_id: str | None = None) -> None:
    if bot_id is None:
        if len(sys.argv) > 1:
            bot_id = sys.argv[1]
        else:
            raise SystemExit("Usage: python -m src.bot.child.main <bot_id>")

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
