from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiohttp import web
from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_engine, get_sessionmaker, init_schema
from src.godfather.routes import routes
from src.models.godfather import GODFATHER_SCHEMA, Base, FatherRegistry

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


async def _init_db(app: web.Application) -> None:
    engine = app["db_engine"]
    await init_schema(engine, GODFATHER_SCHEMA)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Godfather Bot DB initialized (schema: %s)", GODFATHER_SCHEMA)


async def _check_silent_fathers(app: web.Application) -> None:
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
                    select(FatherRegistry).where(
                        FatherRegistry.status == "active",
                        FatherRegistry.is_active.is_(True),
                        FatherRegistry.last_report_at < cutoff,
                    )
                )
                silent = result.scalars().all()
            for father in silent:
                logger.warning(
                    "Silent father detected: %s (last report: %s)",
                    father.father_id,
                    father.last_report_at.isoformat() if father.last_report_at else "never",
                )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Silent father check failed")


async def _close_db(app: web.Application) -> None:
    engine = app.get("db_engine")
    if engine:
        await engine.dispose()


async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_fathers(app)))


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
    logger.info("Godfather Bot starting on port %s", GODFATHER_PORT)
    web.run_app(app, port=GODFATHER_PORT, host="127.0.0.1")


if __name__ == "__main__":
    main()
