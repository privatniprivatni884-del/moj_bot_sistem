from __future__ import annotations

import asyncio
import logging
import os

import aiohttp_jinja2
import jinja2
from aiohttp import web

from src.config import DatabaseConfig, load_config
from src.database import drop_recurring_rule_appointment_id, get_engine, init_schema
from src.godfather.orchestrator import health_loop, stop_managed_fathers
from src.godfather.routes import routes
from src.godfather.telegram.alerts import check_silent_fathers as alerts_check_silent_fathers
from src.models.godfather import GODFATHER_SCHEMA, Base

logger = logging.getLogger(__name__)

GODFATHER_PORT = 8002
SILENT_CHECK_INTERVAL = 3600


def _load_db_config() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=GODFATHER_SCHEMA,
    )


def _init_db_sync(app: web.Application) -> None:
    db_cfg = _load_db_config()
    engine = get_engine(db_cfg)
    app["db_cfg"] = db_cfg
    app["db_engine"] = engine

    cfg = load_config("config")
    token = cfg.godfather.token_encrypted
    owner_id = cfg.godfather.owner_telegram_id
    app["_telegram_token"] = token if token else None
    app["_owner_id"] = owner_id
    app["_telegram_bot"] = None
    # Operativna vidljivost (maskirano — vrednost tokena se NIKAD ne loguje):
    logger.info(
        "Godfather config: owner_id=%s, telegram_token=%s",
        owner_id,
        "SET (TG uključen)" if token else "NONE (TG isključen)",
    )


async def _init_db(app: web.Application) -> None:
    engine = app["db_engine"]
    await init_schema(engine, GODFATHER_SCHEMA)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await drop_recurring_rule_appointment_id(conn, GODFATHER_SCHEMA)
    logger.info("Godfather Bot DB initialized (schema: %s)", GODFATHER_SCHEMA)


async def _check_silent_fathers(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(SILENT_CHECK_INTERVAL)
            await alerts_check_silent_fathers(app)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Silent father check failed")


async def _close_db(app: web.Application) -> None:
    engine = app.get("db_engine")
    if engine:
        await engine.dispose()


async def _start_background_tasks(app: web.Application) -> None:
    app["_health_loop_task"] = asyncio.create_task(health_loop(app))
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_fathers(app)))
    if app.get("_telegram_token"):
        tasks.append(asyncio.create_task(_telegram_bot_task(app)))
    from src.crews.godfather.weekly_review import godfather_ai_loop

    tasks.append(asyncio.create_task(godfather_ai_loop(app)))


async def _cleanup_background_tasks(app: web.Application) -> None:
    # Cleanup order:
    # 1. Health loop task (monitors fathers, should stop first)
    # 2. Other background tasks (silent check, telegram bot, AI loop)
    # 3. stop_managed_fathers (gracefully stops managed father processes)
    task = app.get("_health_loop_task")
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    # Cancel other background tasks
    tasks: list[asyncio.Task] | None = app.get("_bg_tasks")
    if tasks:
        for t in tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass

    await stop_managed_fathers(app)


async def close_dashboard_streams(app: web.Application) -> None:
    for stream in app.get("_dashboard_streams", set()):
        try:
            await stream.write(b"event: close\ndata: {}\n\n")
            await stream.write_eof()
        except Exception:
            logger.exception("Error closing dashboard stream")
    app["_dashboard_streams"].clear()


async def _telegram_error_handler(update, context) -> None:
    logger.error("Telegram handler greska: %s", context.error)
    msg = getattr(update, "effective_message", None)
    if msg:
        try:
            await msg.reply_text(f"\u26a0\ufe0f Greska: {context.error}")
        except Exception:
            logger.exception("Slanje poruke o greski nije uspelo")


def _tg_request_obj():
    """HTTPXRequest sa IPv4 transportom (kućni pattern, v. child build_app)
    ili None ako je TELEGRAM_FORCE_IPV4 isključen.

    Inkident 25.12: default httpx transport → TimedOut ka api.telegram.org
    (mašina bez funkcionalnog IPv6) → polling retry u beskonačnost (10s),
    TG bot ne odgovara. Isti ugovor kao child main._force_ipv4_enabled.
    """
    import os

    from httpx import AsyncHTTPTransport
    from telegram.request import HTTPXRequest

    force = os.environ.get("TELEGRAM_FORCE_IPV4", "true").strip().lower()
    if force in ("0", "false", "no", "off"):
        return None
    return HTTPXRequest(
        httpx_kwargs={"transport": AsyncHTTPTransport(local_address="0.0.0.0")}
    )


async def _telegram_bot_task(app: web.Application) -> None:
    from telegram.error import InvalidToken
    from telegram.ext import Application as TGApplication

    from src.godfather.telegram import register_handlers

    token = app["_telegram_token"]
    request_obj = _tg_request_obj()
    try:
        builder = TGApplication.builder().token(token)
        if request_obj is not None:
            builder = builder.request(request_obj)
        application = builder.build()
    except InvalidToken:
        logger.error("Invalid Telegram token — bot not started")
        app["_telegram_token"] = None
        return

    application.bot_data["db_cfg"] = app["db_cfg"]
    application.bot_data["owner_id"] = app["_owner_id"]
    register_handlers(application)
    application.add_error_handler(_telegram_error_handler)
    app["_telegram_bot"] = application.bot

    async def run_polling():
        """Run polling with auto-restart on failure."""
        nonlocal application
        while True:
            try:
                await application.initialize()
                from src.godfather.telegram.kb_review import register_jobs
                register_jobs(application)
                from telegram import BotCommand

                from src.commands.registry import registry

                menu = [
                    BotCommand(
                        command=s.names["en"],
                        description=(s.help.get("sr") or s.names["en"])[:256],
                    )
                    for s in registry.for_bot("godfather")
                    if not s.hidden and not s.conversation
                ]
                await application.bot.set_my_commands(menu)
                await application.start()
                await application.updater.start_polling()
                # Polling runs in background, wait for cancellation or error
                while True:
                    await asyncio.sleep(60)
                    # Check if updater is still running
                    if not application.updater.running:
                        logger.warning("Updater stopped, restarting...")
                        break
            except asyncio.CancelledError:
                logger.info("Telegram bot task cancelled, stopping gracefully")
                try:
                    await application.updater.stop()
                    await application.stop()
                    await application.shutdown()
                except Exception:
                    logger.exception("Error stopping telegram application")
                raise
            except Exception:
                logger.exception("Telegram bot polling error, restarting in 10s...")
                try:
                    await application.updater.stop()
                    await application.stop()
                    await application.shutdown()
                except Exception:
                    pass
                await asyncio.sleep(10)
                # Create new application instance for retry
                try:
                    application = TGApplication.builder().token(token).build()
                    application.bot_data["db_cfg"] = app["db_cfg"]
                    application.bot_data["owner_id"] = app["_owner_id"]
                    register_handlers(application)
                    application.add_error_handler(_telegram_error_handler)
                    app["_telegram_bot"] = application.bot
                except Exception:
                    logger.exception("Failed to recreate telegram application")
                    await asyncio.sleep(30)

    # Run polling with auto-restart
    await run_polling()


def create_app() -> web.Application:
    app = web.Application()
    _init_db_sync(app)
    app["_bg_tasks"] = []
    templates_dir = os.path.join(os.path.dirname(__file__), "..", "godfather", "templates")
    aiohttp_jinja2.setup(
        app,
        loader=jinja2.FileSystemLoader(templates_dir),
    )
    app.add_routes(routes)
    app["_dashboard_streams"] = set()
    app.on_startup.append(_init_db)
    app.on_startup.append(_start_background_tasks)
    app.on_cleanup.append(_close_db)
    app.on_cleanup.append(_cleanup_background_tasks)
    app.on_shutdown.append(close_dashboard_streams)
    return app


def main() -> None:
    # Kućni standard: setup_logging (httpx/apscheduler/sqlalchemy → WARNING).
    # basicConfig je CURIO TG token kroz httpx INFO logove (inkident 25.12:
    # bot<token> URL u /tmp/godfather.log na svakih 10s).
    from src.logging_config import setup_logging

    setup_logging()

    app = create_app()
    logger.info("Godfather Bot starting on port %s", GODFATHER_PORT)
    web.run_app(app, port=GODFATHER_PORT, host="127.0.0.1")


if __name__ == "__main__":
    main()
