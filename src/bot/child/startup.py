from __future__ import annotations

import asyncio

from sqlalchemy import text as sa_text
from telegram.ext import Application

import src.bot.child as _child
from src.config import INFRA_CONFIG_ID
from src.config.defaults import OWNER_SETTINGS_DEFAULTS
from src.database import bot_schema_name, drop_recurring_rule_appointment_id
from src.services.bot_id import require_bot_id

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
        await drop_recurring_rule_appointment_id(conn, schema)
        for table, col, coltype in (
            ("import_logs", "imported_promotions", "INTEGER"),
            ("import_logs", "imported_promotion_ids", "TEXT"),
            ("import_logs", "imported_service_ids", "TEXT"),
            ("child_bot_questions", "client_telegram_id", "BIGINT"),
            ("child_bot_questions", "client_name", "VARCHAR(255)"),
            ("child_bot_questions", "normalized_text", "VARCHAR(500)"),
            ("child_bot_questions", "context_text", "TEXT"),
            ("child_bot_questions", "member_json", "TEXT"),
            ("child_bot_questions", "reply_mode", "VARCHAR(20)"),
            ("child_bot_questions", "reply_expires_at", "TIMESTAMPTZ"),
            ("child_bot_questions", "answered_to_client_at", "TIMESTAMPTZ"),
            ("child_bot_questions", "reminded_at", "TIMESTAMPTZ"),
            # 23.12 drift fix: SI-3-v2 quality kolone — alembic 20260922 dirao je
            # samo aktivnu šemu (schema=None), per-bot šeme propuštene → father
            # /api/fallback je 500-ovao na knowledge_base.quality_gate_result
            ("knowledge_base", "quality_gate_result", "VARCHAR(20)"),
            ("knowledge_base", "quality_gate_score", "DOUBLE PRECISION"),
            ("knowledge_base", "calibrated_confidence", "DOUBLE PRECISION"),
            ("f_optimizer_change_proposals", "golden_set_version_id", "INTEGER"),
            # F2.1: Owner poslovni settings — defaulti IZ JEDNOG IZVORA
            # (src/config/defaults.py, debt-sweep Task 8); SQL tipovi ostaju
            # eksplicitni; DEFAULT u ALTER-u daje vrednosti POSTOJEĆIM redovima
            ("owners", "booking_type", f"VARCHAR(20) DEFAULT '{OWNER_SETTINGS_DEFAULTS['booking_type']}'"),
            ("owners", "buffer_minutes", f"INTEGER DEFAULT {OWNER_SETTINGS_DEFAULTS['buffer_minutes']}"),
            ("owners", "booking_horizon_days", f"INTEGER DEFAULT {OWNER_SETTINGS_DEFAULTS['booking_horizon_days']}"),
            ("owners", "cancel_deadline_min", f"INTEGER DEFAULT {OWNER_SETTINGS_DEFAULTS['cancel_deadline_min']}"),
            ("owners", "base_currency", f"VARCHAR(10) DEFAULT '{OWNER_SETTINGS_DEFAULTS['base_currency']}'"),
            ("owners", "display_currency", f"VARCHAR(10) DEFAULT '{OWNER_SETTINGS_DEFAULTS['display_currency']}'"),
        ):
            column_exists = await conn.scalar(
                sa_text(
                    "SELECT 1 FROM information_schema.columns"
                    " WHERE table_schema = :schema AND table_name = :tbl AND column_name = :col"
                ),
                {"schema": schema, "tbl": table, "col": col},
            )
            if not column_exists:
                await conn.execute(
                    sa_text(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}")
                )

    return _child.get_sessionmaker(cfg.database)


async def _on_startup(app: Application) -> None:
    bot_id = app.bot_data.get("_bot_id")
    if bot_id is None:
        raise SystemExit(
            "bot_id nije postavljen — child bot se pokreće kao "
            "'python -m src.bot.child.main <bot_id>' (GR-4, bez 'config' fallbacka)"
        )
    try:
        # F3.5: infra "config" put za DB vezu/flagove — bot config živi u DB
        # kešu (refresh ispod); bot-toml put je uklonjen iz load_config.
        cfg = _child.load_config(INFRA_CONFIG_ID)

        # Check feature flag for child degradation
        child_degradation = cfg.father.features.phase2_child_degradation
        father_api_url = cfg.father.api_url

        # F2.4 + fix (a): refresh PRE _setup_db/register; _setup_db dobija
        # bot_id KONVENCIJU šeme (isti izvor koristi child_session).
        from src.config import refresh_bot_config_cache

        cached = await refresh_bot_config_cache(bot_id, cfg.database)
        if cached is None:
            # F3.5: DB je jedini izvor — nema redova = bot nije provisioned.
            # Glasan exit (toml fallback ne postoji; task 16 register-skip
            # grana zamenjena jačim guardom — bots.py:46 overwrite rizik).
            raise SystemExit(
                f"DB assembly None za bot_id={bot_id} — bot nije provisioned "
                "(father.bot_registry/Owner red nedostaje; F3.5: toml fallback "
                "je uklonjen)"
            )
        base_cfg = cached

        setup_cfg = base_cfg.model_copy(deep=True)
        setup_cfg.database.db_schema = bot_schema_name(bot_id)
        sm = await _setup_db(setup_cfg)
        app.bot_data["_sessionmaker"] = sm

        from sqlalchemy import select

        from src.models.child import Owner

        async with sm() as session:
            owner = (
                await session.execute(
                    select(Owner).where(
                        Owner.telegram_id == base_cfg.bot.owner_id
                    )
                )
            ).scalar_one_or_none()
        if owner:
            app.bot_data["_owner_id"] = owner.telegram_id
            app.bot_data["_owner_db_id"] = owner.id
        from src.services.owner_settings import get_owner_is_worker

        if owner:
            app.bot_data["_owner_is_worker"] = await get_owner_is_worker(sm, owner.id)
        else:
            app.bot_data["_owner_is_worker"] = False
        _child.logger.info(
            "Config assembled from DB for bot %s (owner %s)",
            bot_id,
            owner.telegram_id if owner else "?",
        )

        from src.services.registry_client import register_with_father

        try:
            await register_with_father(
                bot_id, base_cfg.bot, cfg.database,
                father_api_url=father_api_url,
            )
            _child.logger.info("Registered with father successfully")
        except Exception as e:
            _child.logger.error("Failed to register with father: %s", e)
            if child_degradation:
                _child.logger.warning("Running in degraded mode - father registration failed")
            else:
                raise

        from src.services.registry_client import event_flush_loop, init_event_queue

        init_event_queue(sm)

        # Start health server if in degraded mode or always for monitoring
        from src.bot.child.health import start_health_server
        from src.services.client_history import no_show_loop
        from src.services.reminders import reminder_loop
        from src.services.reporter import daily_report_loop
        health_port = getattr(cfg.father.health, "health_port_base", 8100) if hasattr(cfg.father, "health") else 8100
        try:
            health_runner = await start_health_server(
                bot_id=bot_id,
                port=health_port,
                sessionmaker=sm,
                degraded_features=[],
                father_available=True,
            )
            app.bot_data["_health_runner"] = health_runner
            _child.logger.info("Health server started on port %s", health_port)
        except Exception as e:
            _child.logger.error("Failed to start health server: %s", e)

        # Start core tasks (always run)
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

        # Conditionally start degraded-mode tasks
        if child_degradation:
            task5 = asyncio.create_task(event_flush_loop(app))
            _REMINDER_TASKS.append(task5)
            _child.logger.info("Event flush loop task started (degraded mode)")
        else:
            task5 = asyncio.create_task(event_flush_loop(app))
            _REMINDER_TASKS.append(task5)
            _child.logger.info("Event flush loop task started")

    except Exception:
        _child.logger.warning("Database not available — bot running without DB", exc_info=True)


REMINDER_AFTER_HOURS = 4


async def questions_loop(app) -> None:
    from datetime import datetime, timezone

    from sqlalchemy import select

    from src.handlers.questions import _owner_message, owner_markup
    from src.models.child import BotQuestion
    from src.services.question_utils import is_quiet_hours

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
                        BotQuestion.status.in_(["pending", "asked"]),
                    )
                )
                questions = result.scalars().all()
                for q in questions:
                    if q.status == "pending":
                        if is_quiet_hours():
                            continue
                        await bot.send_message(
                            chat_id=owner_id,
                            text=_owner_message(q, q.context_text),
                            reply_markup=owner_markup(q.id),
                        )
                        q.status = "asked"
                        q.asked_at = datetime.now(timezone.utc)
                    elif q.status == "asked" and q.reminded_at is None and q.asked_at:
                        elapsed = datetime.now(timezone.utc) - q.asked_at
                        if (
                            elapsed.total_seconds() >= REMINDER_AFTER_HOURS * 3600
                            and not is_quiet_hours()
                        ):
                            await bot.send_message(
                                chat_id=owner_id,
                                text=(
                                    f"⏰ *Podsetnik:* klijent još čeka odgovor na pitanje:\n"
                                    f"{q.question}"
                                ),
                            )
                            q.reminded_at = datetime.now(timezone.utc)
                await session.commit()
        except asyncio.CancelledError:
            break
        except Exception:
            _child.logger.exception("Questions loop failed")


async def handle_bot_answer(update, context) -> bool:
    from datetime import datetime, timezone

    from sqlalchemy import select
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    from src.handlers.questions import _members_of
    from src.models.child import BotAnswer, BotQuestion
    from src.services.registry_client import send_event_to_father

    owner_id = context.bot_data.get("_owner_id")
    owner_db_id = context.bot_data.get("_owner_db_id")
    sm = context.bot_data.get("_sessionmaker")
    bot_id = require_bot_id(context)
    if not owner_id or not owner_db_id or not sm:
        return False
    if update.effective_user.id != owner_id:
        return False

    now = datetime.now(timezone.utc)
    reply_target = context.user_data.get("_reply_target")

    async with sm() as session:
        if reply_target:
            expires_at = reply_target.get("expires_at")
            if expires_at and expires_at > now:
                question = await session.get(BotQuestion, reply_target["question_id"])
                if question and question.status in ("pending", "asked"):
                    mode = reply_target.get("mode", "single")
                    members = _members_of(question)
                    target_ids = (
                        [m["telegram_id"] for m in members]
                        if mode == "group"
                        else ([members[0]["telegram_id"]] if members else [])
                    )
                    if not target_ids and question.client_telegram_id:
                        target_ids = [question.client_telegram_id]
                    answer_text = update.message.text
                    for target_id in target_ids:
                        try:
                            await context.bot.send_message(
                                chat_id=target_id,
                                text=f"*Odgovor vlasnika:*\n{answer_text}",
                            )
                        except Exception:
                            _child.logger.exception(
                                "Failed to send answer to client %s", target_id
                            )
                    answer = BotAnswer(question_id=question.id, answer=answer_text)
                    session.add(answer)
                    question.status = "answered"
                    question.answered_at = now
                    question.answered_to_client_at = now
                    question.reply_expires_at = None
                    await session.commit()
                    context.user_data.pop("_reply_target", None)
                    await update.message.reply_text(
                        "Hvala na odgovoru! ✅",
                        reply_markup=InlineKeyboardMarkup(
                            [
                                [
                                    InlineKeyboardButton(
                                        "Neka bot ubuduće sam odgovara",
                                        callback_data=f"q:kb:{question.id}",
                                    )
                                ]
                            ]
                        ),
                    )
                    try:
                        await send_event_to_father(
                            bot_id,
                            "question_answered",
                            {
                                "question_id": question.id,
                                "answer_text": answer_text,
                                "mode": mode,
                                "target_count": len(target_ids),
                            },
                        )
                    except Exception:
                        _child.logger.exception("Failed to send question_answered event")
                    return True
            context.user_data.pop("_reply_target", None)
            return False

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
        if not q or q.source == "escalation":
            return False

        answer = BotAnswer(
            question_id=q.id,
            answer=update.message.text,
        )
        session.add(answer)
        q.status = "answered"
        q.answered_at = now
        await session.commit()

    await update.message.reply_text("Hvala na odgovoru! ✅")
    return True


async def _on_shutdown(app: Application) -> None:
    for t in _REMINDER_TASKS:
        t.cancel()
    _REMINDER_TASKS.clear()
    from src.database import close_all

    await close_all()
