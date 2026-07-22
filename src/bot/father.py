from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiohttp import web
from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_engine, get_sessionmaker, init_schema
from src.father.routes import routes
from src.models.father import FATHER_SCHEMA, Base, BotRegistry
from src.services.monthly_report import monthly_report_loop

logger = logging.getLogger(__name__)

FATHER_PORT = 8001
SILENT_CHECK_INTERVAL = 3600  # every hour


def _load_db_config() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )


def _init_db_sync(app: web.Application) -> None:
    db_cfg = _load_db_config()
    engine = get_engine(db_cfg)
    app["db_cfg"] = db_cfg
    app["db_engine"] = engine


async def _init_db(app: web.Application) -> None:
    engine = app["db_engine"]
    await init_schema(engine, FATHER_SCHEMA)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Father Bot DB initialized (schema: %s)", FATHER_SCHEMA)


async def _check_silent_bots(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(SILENT_CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
            sm = get_sessionmaker(db_cfg)
            async with sm() as session:
                result = await session.execute(
                    select(BotRegistry).where(
                        BotRegistry.status == "active",
                        BotRegistry.is_active.is_(True),
                        BotRegistry.last_report_at < cutoff,
                    )
                )
                silent = result.scalars().all()
            for bot in silent:
                logger.warning(
                    "Silent bot detected: %s (template: %s, last report: %s)",
                    bot.bot_id,
                    bot.template,
                    bot.last_report_at.isoformat() if bot.last_report_at else "never",
                )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Silent bot check failed")


async def _close_db(app: web.Application) -> None:
    engine = app.get("db_engine")
    if engine:
        await engine.dispose()


async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_bots(app)))
    tasks.append(asyncio.create_task(monthly_report_loop(app)))


async def _stop_background_tasks(app: web.Application) -> None:
    tasks: list[asyncio.Task] | None = app.get("_bg_tasks")
    if tasks:
        for t in tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass


def create_app() -> web.Application:
    app = web.Application()
    _init_db_sync(app)
    app["_bg_tasks"] = []
    app.add_routes(routes)
    app.on_startup.append(_init_db)
    app.on_startup.append(_start_background_tasks)
    app.on_cleanup.append(_close_db)
    app.on_cleanup.append(_stop_background_tasks)
    return app


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app = create_app()
    logger.info("Father Bot starting on port %s", FATHER_PORT)
    web.run_app(app, port=FATHER_PORT, host="127.0.0.1")


if __name__ == "__main__":
    main()
