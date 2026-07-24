from __future__ import annotations

from sqlalchemy import text as sa_text
from telegram.ext import Application

import src.bot.child as _child

_REMINDER_TASKS: list[_child.asyncio.Task] = []


async def _setup_db(cfg):
    import src.database
    from src.models.child import Base

    engine = src.database.get_engine(cfg.database)
    schema = cfg.database.db_schema

    await src.database.init_schema(engine, schema)
    async with engine.begin() as conn:
        child_tables = [t for t in Base.metadata.tables.values() if not t.schema]
        await conn.run_sync(Base.metadata.create_all, tables=child_tables)
        try:
            await conn.execute(
                sa_text("ALTER TABLE client_history ADD COLUMN total_no_shows INTEGER DEFAULT 0")
            )
        except Exception:
            pass

    return _child.get_sessionmaker(cfg.database)


async def _on_startup(app: Application) -> None:
    bot_id = app.bot_data.get("_bot_id", "config")
    try:
        cfg = _child.load_config(bot_id)

        sm = await _setup_db(cfg)

        async with sm() as session:
            owner = await _child.sync_config_to_db(cfg, session)
        app.bot_data["_sessionmaker"] = sm
        if owner:
            app.bot_data["_owner_id"] = owner.telegram_id
            app.bot_data["_owner_db_id"] = owner.id
        _child.logger.info(
            "Database synced for bot %s (owner %s)", bot_id, owner.telegram_id if owner else "?"
        )

        from sqlalchemy import select

        from src.models.child import Location as LocationModel

        for loc_name, loc_data in cfg.bot.locations.items():
            existing = await session.execute(
                select(LocationModel).where(
                    LocationModel.owner_id == owner.id,
                    LocationModel.name == loc_name,
                )
            )
            existing_loc = existing.scalar_one_or_none()
            if existing_loc:
                existing_loc.address = loc_data.get("address", "")
            else:
                session.add(
                    LocationModel(
                        owner_id=owner.id,
                        name=loc_name,
                        address=loc_data.get("address", ""),
                    )
                )
        await session.commit()

        from src.services.registry_client import register_with_father

        await register_with_father(bot_id, cfg.bot, cfg.database)

        from src.services.client_history import no_show_loop
        from src.services.reminders import reminder_loop
        from src.services.reporter import daily_report_loop

        task = _child.asyncio.create_task(reminder_loop(app))
        _REMINDER_TASKS.append(task)
        _child.logger.info("Reminder task started")
        task2 = _child.asyncio.create_task(no_show_loop(app))
        _REMINDER_TASKS.append(task2)
        _child.logger.info("No-show task started")
        task3 = _child.asyncio.create_task(daily_report_loop(app))
        _REMINDER_TASKS.append(task3)
        _child.logger.info("Daily report task started")
    except Exception:
        _child.logger.warning("Database not available — bot running without DB", exc_info=True)


async def _on_shutdown(app: Application) -> None:
    for t in _REMINDER_TASKS:
        t.cancel()
    _REMINDER_TASKS.clear()
    from src.database import close_all

    await close_all()
