from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiohttp import web
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.config import DatabaseConfig
from src.crews.father.monitor import ai_monitor_loop
from src.database import get_engine, get_sessionmaker, init_schema
from src.father.client_crew import ClientCrew
from src.father.crew_db import get_clients_with_changes, get_owners_with_changes
from src.father.owner_crew import OwnerCrew
from src.father.routes import routes
from src.father.supervisor_crew import SupervisorCrew
from src.models.father import FATHER_SCHEMA, Base, BotRegistry
from src.services.father_feature_requests import upsert_feature_request
from src.services.godfather_forwarder import (
    forward_pending_feature_requests,
    forward_system_report,
)
from src.services.monthly_report import monthly_report_loop

logger = logging.getLogger(__name__)

FATHER_PORT = 8001
SILENT_CHECK_INTERVAL = 3600  # every hour
CYCLE_INTERVAL = 60  # crew loop check interval (seconds)
MAX_PER_CYCLE = 10  # max LLM calls per cycle
SUPERVISOR_INTERVAL = 86400  # supervisor runs daily (24h)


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

    father_tables = [t for t in Base.metadata.sorted_tables if t.schema == FATHER_SCHEMA]
    if not father_tables:
        raise RuntimeError("No father schema tables registered in metadata")

    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all, tables=father_tables, checkfirst=True
        )

    async with engine.begin() as conn:
        for table, col, coltype in (
            ("bot_registry", "last_event_at", "TIMESTAMPTZ"),
            ("bot_registry", "last_analyzed_at", "TIMESTAMPTZ"),
            ("bot_events", "event_key", "VARCHAR(64)"),
            ("bot_events", "processed", "BOOLEAN"),
        ):
            column_exists = await conn.scalar(
                text(
                    "SELECT 1 FROM information_schema.columns"
                    " WHERE table_schema = :schema AND table_name = :tbl AND column_name = :col"
                ),
                {"schema": FATHER_SCHEMA, "tbl": table, "col": col},
            )
            if not column_exists:
                await conn.execute(
                    text(
                        f"ALTER TABLE {FATHER_SCHEMA}.{table} ADD COLUMN {col} {coltype}"
                    )
                )

        await _migrate_event_key_unique(conn)

    logger.info("Father Bot DB initialized (schema: %s)", FATHER_SCHEMA)


async def _migrate_event_key_unique(conn) -> None:
    constraint_name = "uq_bot_events_bot_id_event_key"
    exists = await conn.scalar(
        text(
            "SELECT 1 FROM pg_constraint c"
            " JOIN pg_namespace n ON n.oid = c.connamespace"
            " WHERE n.nspname = :schema AND c.conname = :name"
        ),
        {"schema": FATHER_SCHEMA, "name": constraint_name},
    )
    if exists:
        return
    await conn.execute(
        text(
            f"DELETE FROM {FATHER_SCHEMA}.bot_events a"
            f" USING {FATHER_SCHEMA}.bot_events b"
            " WHERE a.event_key IS NOT NULL"
            " AND b.event_key IS NOT NULL"
            " AND a.bot_id = b.bot_id"
            " AND a.event_key = b.event_key"
            " AND a.id > b.id"
        )
    )
    await conn.execute(
        text(
            f"ALTER TABLE {FATHER_SCHEMA}.bot_events"
            f" ADD CONSTRAINT {constraint_name} UNIQUE (bot_id, event_key)"
        )
    )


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
                        or_(BotRegistry.last_report_at.is_(None), BotRegistry.last_report_at < cutoff),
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


async def _crew_loop(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(CYCLE_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            sm = get_sessionmaker(db_cfg)

            owners = await get_owners_with_changes(sm)
            for owner in owners[:MAX_PER_CYCLE]:
                try:
                    crew = OwnerCrew(
                        sm, owner["bot_id"], owner["owner_telegram_id"], owner["template"]
                    )
                    insights = await crew.run()
                    logger.info("OwnerCrew[%s]: %d insights", owner["bot_id"], len(insights))
                except Exception:
                    logger.exception("OwnerCrew failed for %s", owner["bot_id"])

            clients = await get_clients_with_changes(sm)
            for client in clients[:MAX_PER_CYCLE]:
                try:
                    # ClientCrew runs on behalf of all clients of this bot
                    crew = ClientCrew(sm, client["bot_id"])
                    logger.info("ClientCrew[%s]: ready", client["bot_id"])
                except Exception:
                    logger.exception("ClientCrew init failed for %s", client["bot_id"])

            logger.debug(
                "Crew cycle complete: %d owners, %d clients processed",
                min(len(owners), MAX_PER_CYCLE),
                min(len(clients), MAX_PER_CYCLE),
            )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Crew loop failed")


async def _supervisor_loop(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(SUPERVISOR_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            sm = get_sessionmaker(db_cfg)

            crew = SupervisorCrew(sm, "father")
            report = await crew.run_daily_analysis()
            logger.info(
                "Supervisor daily report: %d recommendations",
                len(report.recommendations),
            )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Supervisor loop failed")


FEATURE_REQUEST_PULL_INTERVAL = 3600


async def _collect_feature_requests(
    bot_registrations: list,
    sm: async_sessionmaker[AsyncSession],
    preparer=None,
) -> list[dict]:
    from src.father.validation import is_valid_bot_id

    collected = []
    for bot in bot_registrations:
        if not bot.is_active:
            continue
        if not is_valid_bot_id(bot.bot_id):
            logger.warning("Skipping invalid bot_id during feature pull: %r", bot.bot_id)
            continue
        try:
            schema = bot.bot_id.replace("-", "_")
            quoted = preparer.quote_schema(schema) if preparer else schema
            async with sm() as session:
                await session.execute(text(f"SET search_path TO {quoted}"))
                result = await session.execute(
                    text("SELECT * FROM feature_requests WHERE is_sent_to_father = FALSE")
                )
                rows = result.mappings().all()
                for row in rows:
                    collected.append(
                        {
                            "child_bot_id": bot.bot_id,
                            "request_type": row["request_type"],
                            "description": row["description"],
                            "created_at": row.get("created_at"),
                        }
                    )
                    await session.execute(
                        text("UPDATE feature_requests SET is_sent_to_father = TRUE WHERE id = :id"),
                        {"id": row["id"]},
                    )
                await session.commit()
        except Exception:
            logger.exception("Failed to collect feature requests from %s", bot.bot_id)
    return collected


async def _feature_request_pull_loop(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(FEATURE_REQUEST_PULL_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            sm = get_sessionmaker(db_cfg)

            async with sm() as session:
                result = await session.execute(
                    select(BotRegistry).where(BotRegistry.is_active.is_(True))
                )
                bots = result.scalars().all()

            requests = await _collect_feature_requests(
                bots,
                sm,
                preparer=get_engine(db_cfg).dialect.identifier_preparer,
            )
            async with sm() as session:
                for req in requests:
                    await upsert_feature_request(
                        session=session,
                        child_bot_id=req["child_bot_id"],
                        request_type=req["request_type"],
                        description=req["description"],
                        created_at=req.get("created_at"),
                    )
                await session.commit()
            if requests:
                logger.info(
                    "Feature request pull: %d requests from %d bots",
                    len(requests),
                    len(bots),
                )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Feature request pull loop failed")


GODFATHER_FORWARD_INTERVAL = 3600


async def _godfather_forward_loop(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(GODFATHER_FORWARD_INTERVAL)
            result = await forward_system_report(app)
            logger.info("Godfather forward (system report): %s", result)
            fr_results = await forward_pending_feature_requests(app)
            if fr_results:
                logger.info(
                    "Godfather forward (feature requests): %d forwarded",
                    len(fr_results),
                )
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Godfather forward loop failed")


async def _close_db(app: web.Application) -> None:
    engine = app.get("db_engine")
    if engine:
        await engine.dispose()


async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_bots(app)))
    tasks.append(asyncio.create_task(_crew_loop(app)))
    tasks.append(asyncio.create_task(_supervisor_loop(app)))
    tasks.append(asyncio.create_task(monthly_report_loop(app)))
    tasks.append(asyncio.create_task(_feature_request_pull_loop(app)))
    tasks.append(asyncio.create_task(_godfather_forward_loop(app)))
    tasks.append(asyncio.create_task(ai_monitor_loop(app)))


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
