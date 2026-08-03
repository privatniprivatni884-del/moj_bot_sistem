from __future__ import annotations

import asyncio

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
        for col, coltype in (
            ("imported_promotions", "INTEGER"),
            ("imported_promotion_ids", "TEXT"),
            ("imported_service_ids", "TEXT"),
        ):
            try:
                await conn.execute(
                    sa_text(
                        f"ALTER TABLE import_logs ADD COLUMN {col} {coltype} DEFAULT "
                        + ("'0'" if coltype == "INTEGER" else "''")
                    )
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
        task4 = asyncio.create_task(questions_loop(app))
        _REMINDER_TASKS.append(task4)
        _child.logger.info("Questions loop task started")
    except Exception:
        _child.logger.warning("Database not available — bot running without DB", exc_info=True)


async def questions_loop(app) -> None:
    from datetime import datetime, timezone

    from sqlalchemy import select

    from src.models.child import BotQuestion

    while True:
        try:
            await asyncio.sleep(60)
            sm = app.bot_data.get("_sessionmaker")
            owner_id = app.bot_data.get("_owner_id")
            owner_db_id = app.bot_data.get("_owner_db_id")
            bot = app.bot
            if not sm or not owner_id or not owner_db_id or not bot:
                continue

            async with sm() as session:
                result = await session.execute(
                    select(BotQuestion).where(
                        BotQuestion.owner_id == owner_db_id,
                        BotQuestion.status == "pending",
                    )
                )
                pending = result.scalars().all()
                for q in pending:
                    await bot.send_message(
                        chat_id=owner_id,
                        text=f"🤖 *Pitanje:*\n{q.question}",
                    )
                    q.status = "asked"
                    q.asked_at = datetime.now(timezone.utc)
                await session.commit()
        except asyncio.CancelledError:
            break
        except Exception:
            _child.logger.exception("Questions loop failed")


async def handle_bot_answer(update, context) -> bool:
    from datetime import datetime, timezone

    from sqlalchemy import select

    from src.models.child import BotAnswer, BotQuestion

    owner_id = context.bot_data.get("_owner_id")
    owner_db_id = context.bot_data.get("_owner_db_id")
    sm = context.bot_data.get("_sessionmaker")
    if not owner_id or not owner_db_id or not sm:
        return False
    if update.effective_user.id != owner_id:
        return False

    async with sm() as session:
        result = await session.execute(
            select(BotQuestion)
            .where(
                BotQuestion.owner_id == owner_db_id,
                BotQuestion.status == "asked",
            )
            .order_by(BotQuestion.asked_at.desc())
            .limit(1)
        )
        q = result.scalar_one_or_none()
        if not q:
            return False

        answer = BotAnswer(
            question_id=q.id,
            answer=update.message.text,
        )
        session.add(answer)
        q.status = "answered"
        q.answered_at = datetime.now(timezone.utc)
        await session.commit()

    await update.message.reply_text("Hvala na odgovoru! ✅")
    return True


async def _on_shutdown(app: Application) -> None:
    for t in _REMINDER_TASKS:
        t.cancel()
    _REMINDER_TASKS.clear()
    from src.database import close_all

    await close_all()
