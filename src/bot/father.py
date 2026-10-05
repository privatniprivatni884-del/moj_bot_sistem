from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiohttp import web
from sqlalchemy import or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.config import DatabaseConfig
from src.crews.father.monitor import ai_monitor_loop
from src.crews.father.supervisor import supervisor_loop
from src.database import (
    drop_recurring_rule_appointment_id,
    get_engine,
    get_sessionmaker,
    init_schema,
)
from src.father.routes import routes
from src.father.scheduler import setup_scheduler
from src.father.selfimprove.scheduler import daily_outcome_job
from src.models.father import FATHER_SCHEMA, Base, BotRegistry
from src.models.godfather import FatherRegistry
from src.services.father_feature_requests import upsert_feature_request
from src.services.godfather_forwarder import (
    forward_pending_feature_requests,
    forward_system_report,
)
from src.services.monthly_report import monthly_report_loop

logger = logging.getLogger(__name__)

FATHER_PORT = 8001
SILENT_CHECK_INTERVAL = 3600  # every hour


def _load_db_config(schema: str = FATHER_SCHEMA) -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=schema,
    )


def _init_db_sync(app: web.Application) -> None:
    db_cfg = _load_db_config(app["schema"])
    engine = get_engine(db_cfg)
    app["_pending_db_cfg"] = db_cfg
    app["db_cfg"] = db_cfg
    app["db_engine"] = engine


async def _init_db(app: web.Application) -> None:
    engine = app["db_engine"]
    schema = app.get("schema", FATHER_SCHEMA)

    await init_schema(engine, schema)

    father_tables = [t for t in Base.metadata.sorted_tables if t.schema == schema]
    if not father_tables:
        raise RuntimeError("No father schema tables registered in metadata")

    async with engine.begin() as conn:
        # DGR-51b: Use create_all with checkfirst=True for bootstrap
        # NOT Alembic: this is schema bootstrap, not migration.
        # Alembic is for schema EVOLUTION (v1->v2 with rollback).
        # Here we just need tables to exist. checkfirst=True is idempotent.
        await conn.run_sync(
            Base.metadata.create_all, tables=father_tables, checkfirst=True
        )
        await drop_recurring_rule_appointment_id(conn, FATHER_SCHEMA)

    async with engine.begin() as conn:
        for table, col, coltype in (
            ("bot_registry", "father_id", "VARCHAR(255) DEFAULT ''"),
            ("bot_registry", "last_event_at", "TIMESTAMPTZ"),
            ("bot_registry", "last_analyzed_at", "TIMESTAMPTZ"),
            ("bot_events", "event_key", "VARCHAR(64)"),
            ("bot_events", "processed", "BOOLEAN"),
            ("monthly_reports", "questions_total", "INTEGER"),
            ("monthly_reports", "questions_answered", "INTEGER"),
            ("monthly_reports", "clients_with_bookings", "INTEGER"),
            ("monthly_reports", "clients_with_cancellations", "INTEGER"),
            ("monthly_reports", "cancellation_rate", "FLOAT"),
            ("monthly_reports", "visited_not_booked", "INTEGER"),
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

    # DGR-45: Father self-registration at startup
    await _register_father_self(app)


async def _register_father_self(app: web.Application) -> None:
    """Register this father instance in the father_registry."""
    father_id = app.get("father_id")
    port = app.get("port")
    schema = app.get("schema", FATHER_SCHEMA)
    db_cfg = app.get("db_cfg")

    if not all([father_id, port, db_cfg]):
        logger.warning("Cannot register father: missing father_id, port, or db_cfg")
        return

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        row = result.scalar_one_or_none()
        if row:
            # Update existing
            row.schema_name = schema
            row.port = port
            row.is_active = True
            row.status = "active"
            logger.info("Updated father_registry: %s (schema=%s, port=%s)", father_id, schema, port)
        else:
            # Insert new
            from src.models.godfather import FatherRegistry as FatherRegistryModel
            row = FatherRegistryModel(
                father_id=father_id,
                schema_name=schema,
                port=port,
                is_active=True,
                status="active",
            )
            session.add(row)
            logger.info("Registered father in registry: %s (schema=%s, port=%s)", father_id, schema, port)
        await session.commit()


async def _deregister_father_self(app: web.Application) -> None:
    """Deregister this father instance from the father_registry on shutdown."""
    father_id = app.get("father_id")
    port = app.get("port")
    db_cfg = app.get("db_cfg")
    if not all([father_id, port, db_cfg]):
        return
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        await session.execute(
            update(FatherRegistry)
            .where(FatherRegistry.father_id == father_id)
            .values(is_active=False, status="stopped")
        )
        await session.commit()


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


DAILY_OUTCOME_CHECK_INTERVAL = 3600


async def _daily_outcome_loop(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(DAILY_OUTCOME_CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            now = datetime.now(timezone.utc)
            if now.hour != 2:
                continue
            summary = await daily_outcome_job(db_cfg=db_cfg)
            logger.info("Daily outcome measurement: %s", summary)
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Daily outcome loop failed")


async def _close_db(app: web.Application) -> None:
    engine = app.get("db_engine")
    if engine:
        await engine.dispose()


async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_bots(app)))
    tasks.append(asyncio.create_task(supervisor_loop(app)))
    tasks.append(asyncio.create_task(monthly_report_loop(app)))
    tasks.append(asyncio.create_task(_feature_request_pull_loop(app)))
    tasks.append(asyncio.create_task(_godfather_forward_loop(app)))
    tasks.append(asyncio.create_task(ai_monitor_loop(app)))
    tasks.append(asyncio.create_task(_daily_outcome_loop(app)))

    # Setup scheduled jobs (includes proactive KB cron) and store scheduler tasks
    scheduler_tasks = setup_scheduler(app)
    app["_scheduler_tasks"] = scheduler_tasks

    # Register provider-level circuit breakers so gauges exist before traffic (A25)
    from src.father.observability.circuit_breaker import get_circuit
    get_circuit("groq")
    get_circuit("openrouter")


async def _stop_background_tasks(app: web.Application) -> None:
    # Cancel scheduler tasks FIRST
    scheduler_tasks: list[asyncio.Task] = app.get("_scheduler_tasks", [])
    if scheduler_tasks:
        for t in scheduler_tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass

    # Then cancel bg_tasks
    tasks: list[asyncio.Task] | None = app.get("_bg_tasks")
    if tasks:
        for t in tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass


async def _on_shutdown(app: web.Application) -> None:
    """Handle graceful shutdown: deregister father and cancel all tasks."""
    await _deregister_father_self(app)
    # Cancel scheduler tasks FIRST
    scheduler_tasks: list[asyncio.Task] = app.get("_scheduler_tasks", [])
    for t in scheduler_tasks:
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            pass
    # Then cancel bg_tasks
    tasks: list[asyncio.Task] | None = app.get("_bg_tasks")
    if tasks:
        for t in tasks:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass


def create_app(
    father_id: str = "father1",
    port: int = FATHER_PORT,
    schema: str = FATHER_SCHEMA,
) -> web.Application:
    app = web.Application()
    app["father_id"] = father_id
    app["port"] = port
    app["schema"] = schema
    _init_db_sync(app)
    app["_bg_tasks"] = []
    app["experiment_abtest_enabled"] = True
    app["bandit_enabled"] = True
    app["cross_template_enabled"] = True
    app.add_routes(routes)
    app.on_startup.append(_init_db)
    app.on_startup.append(_start_background_tasks)
    app.on_shutdown.append(_on_shutdown)
    app.on_cleanup.append(_close_db)
    app.on_cleanup.append(_stop_background_tasks)
    return app


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Father coordination service")
    parser.add_argument("--father-id", default="father1")
    parser.add_argument("--port", type=int, default=FATHER_PORT)
    parser.add_argument("--schema", default=FATHER_SCHEMA)
    args = parser.parse_args(argv)

    if args.schema != FATHER_SCHEMA:
        from src.models.father import rebind_father_schema

        rebind_father_schema(args.schema)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app = create_app(args.father_id, args.port, args.schema)
    logger.info("Father %s starting on port %s", args.father_id, args.port)
    web.run_app(app, port=args.port, host="127.0.0.1")


if __name__ == "__main__":
    main()
