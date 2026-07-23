from __future__ import annotations

import asyncio
import logging

from sqlalchemy import text as sa_text
from telegram import ReplyKeyboardMarkup, Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from src.config import load_config
from src.database import get_sessionmaker
from src.handlers.backup_cmd import backup_handler
from src.handlers.blacklist import block_handler, list_blocked_handler, unblock_handler
from src.handlers.booking import booking_callback_handler, show_services_for_booking
from src.handlers.bulk_import import (
    export_handler,
    import_callback_handler,
    import_file_handler,
    import_handler,
    import_log_handler,
    template_csv_handler,
    template_json_handler,
    undo_import_handler,
)
from src.handlers.cancel import cancel_callback_handler, cancel_handler, show_my_appointments
from src.handlers.client_commands import (
    client_handler,
    client_search_handler,
    mark_arrival_handler,
    my_clients_handler,
)
from src.handlers.employee_schedule import schedule_handler
from src.handlers.employees import (
    add_employee_handler,
    list_employees_handler,
    remove_employee_handler,
)
from src.handlers.guidance import guidance_text_handler, help_callback_handler, help_handler
from src.handlers.notify_clients import notify_clients_handler
from src.handlers.promotion import promotion_callback_handler, promotion_handler
from src.handlers.report import daily_report_handler
from src.handlers.schedule_override import (
    delete_override_handler,
    list_overrides_handler,
    modify_day_handler,
    non_working_day_handler,
    non_working_period_handler,
    working_day_handler,
)
from src.handlers.services import add_service_handler, remove_service_handler
from src.handlers.unmet_demand import unmet_demand_handler
from src.services.auth import UserScope, resolve_scope
from src.services.onboarding import sync_config_to_db

logger = logging.getLogger(__name__)


OWNER_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["📅 Zakaži termin", "❌ Otkaži termin"],
        ["📋 Termini", "🛠 Usluge"],
        ["📊 Izveštaji", "⚙️ Podešavanja"],
    ],
    resize_keyboard=True,
)

CLIENT_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["📋 Usluge", "📅 Zakaži termin"],
        ["❌ Otkaži termin"],
    ],
    resize_keyboard=True,
)

SCOPE_KEY: str = "user_scope"


def _get_scope(update: Update, owner_id: int) -> UserScope:
    user = update.effective_user
    if user is None:
        return UserScope.UNKNOWN
    return resolve_scope(user.id, owner_id=owner_id)


def _store_scope(context: ContextTypes.DEFAULT_TYPE, scope: UserScope) -> None:
    context.user_data[SCOPE_KEY] = scope.value


async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from sqlalchemy import select

    from src.models.child import Service

    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return
    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner_id).limit(1)
        )
        if result.scalar_one_or_none() is not None:
            return

    from src.handlers.guidance_owner import start_owner_wizard
    await start_owner_wizard(update, context)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    scope = _get_scope(update, cfg.bot.owner_id)
    _store_scope(context, scope)

    user = update.effective_user
    name = user.first_name if user else ""

    if scope == UserScope.OWNER:
        await update.message.reply_text(
            f"Dobrodošli {name}! (vlasnik)",
            reply_markup=OWNER_KEYBOARD,
        )
    else:
        await update.message.reply_text(
            "Dobrodošli! Izaberite opciju:",
            reply_markup=CLIENT_KEYBOARD,
        )

    if scope == UserScope.OWNER:
        await _maybe_start_onboarding(update, context)


async def health(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("OK")


async def show_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not cfg.bot.services:
        await update.message.reply_text("Trenutno nema dostupnih usluga.")
        return
    lines = ["Dostupne usluge:"]
    for s in cfg.bot.services:
        lines.append(f"• {s.name} — {s.duration_minutes}min" + (f" ({s.price}€)" if s.price else ""))
    await update.message.reply_text("\n".join(lines))


MENU_HANDLERS: dict[str, str | None] = {
    "📋 Usluge": "services",
    "📅 Zakaži termin": None,
    "❌ Otkaži termin": None,
    "📋 Termini": None,
    "🛠 Usluge": None,
    "📊 Izveštaji": None,
    "⚙️ Podešavanja": None,
}


async def show_owner_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from datetime import date

    from sqlalchemy import select
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup

    from src.models.child import Appointment

    user = update.effective_user
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not user or user.id != cfg.bot.owner_id:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    today = date.today()
    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.owner_id == context.bot_data.get("_owner_db_id"))
            .where(Appointment.appointment_date >= today)
            .where(Appointment.status == "confirmed")
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await update.message.reply_text("Nema predstojećih termina.")
        return
    for a in apts:
        date_str = a.appointment_date.strftime("%d.%m.%Y")
        time_str = a.start_time.strftime("%H:%M")
        name = a.client_name or "nepoznato"
        text = f"📅 {date_str} {time_str}\n👤 {name}"
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("✏️ Izmeni", callback_data=f"edit_sel:{a.id}")],
        ])
        await update.message.reply_text(text, reply_markup=kb)


async def show_owner_services_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🛠 Upravljanje uslugama:\n\n"
        "/dodaj_usluga <naziv> <min> <cena> — Dodaj uslugu\n"
        "/obrisi_usluga <id> — Obriši uslugu\n"
        "/neostvareni_zahtevi — Pregled neostvarenih zahteva\n"
        "/obavesti_klijente <usluga> — Obavesti klijente\n"
        "/promocija <tekst> — Pošalji promociju"
    )


async def show_owner_reports(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "📊 Izveštaji:\n\n"
        "/dnevni_izvestaj — Današnji izveštaj\n"
        "/statistika — Statistika\n"
        "/moji_klijenti — Lista klijenata\n"
        "/backup — Backup baze"
    )


async def show_owner_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "⚙️ Podešavanja:\n\n"
        "👤 Zaposleni:\n"
        "  /dodaj_zaposlenog <ime> [@telegram]\n"
        "  /ukloni_zaposlenog <id>\n"
        "  /lista_zaposlenih\n"
        "  /raspored_zaposlenog <id>\n\n"
        "🚫 Blokade:\n"
        "  /blokiraj <telegram_id> [razlog]\n"
        "  /odblokiraj <telegram_id>\n"
        "  /lista_blokiranih\n\n"
        "📅 Izuzeci rasporeda:\n"
        "  /neradni_dan <datum> — neradni dan\n"
        "  /neradni_period <od> <do> — period neradnih dana\n"
        "  /radni_dan <datum> <od> <do> — vanredni radni dan\n"
        "  /izmeni_dan <datum> <od> <do> — izmena radnog vremena\n"
        "  /raspored_override — pregled izuzetaka\n"
        "  /obrisi_izuzetak <datum> — briše izuzetak"
    )


async def on_menu_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    if text == "📅 Zakaži termin":
        await show_services_for_booking(update, context)
    elif text == "❌ Otkaži termin":
        await show_my_appointments(update, context)
    elif text == "📋 Usluge":
        await show_services(update, context)
    elif text == "📋 Termini":
        await show_owner_appointments(update, context)
    elif text == "🛠 Usluge":
        await show_owner_services_menu(update, context)
    elif text == "📊 Izveštaji":
        await show_owner_reports(update, context)
    elif text == "⚙️ Podešavanja":
        await show_owner_settings(update, context)


_REMINDER_TASKS: list[asyncio.Task] = []


async def _on_startup(app: Application) -> None:
    bot_id = app.bot_data.get("_bot_id", "config")
    try:
        cfg = load_config(bot_id)
        from src.database import get_engine, init_schema
        from src.models.child import Base

        engine = get_engine(cfg.database)
        schema = cfg.database.db_schema

        await init_schema(engine, schema)
        async with engine.begin() as conn:
            child_tables = [
                t for t in Base.metadata.tables.values()
                if not t.schema
            ]
            await conn.run_sync(Base.metadata.create_all, tables=child_tables)
            try:
                await conn.execute(sa_text("ALTER TABLE client_history ADD COLUMN total_no_shows INTEGER DEFAULT 0"))
            except Exception:
                pass

        sm = get_sessionmaker(cfg.database)
        async with sm() as session:
            owner = await sync_config_to_db(cfg, session)
        app.bot_data["_sessionmaker"] = sm
        if owner:
            app.bot_data["_owner_id"] = owner.telegram_id
            app.bot_data["_owner_db_id"] = owner.id
        logger.info("Database synced for bot %s (owner %s)", bot_id, owner.telegram_id if owner else "?")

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
                session.add(LocationModel(
                    owner_id=owner.id,
                    name=loc_name,
                    address=loc_data.get("address", ""),
                ))
        await session.commit()

        from src.services.registry_client import register_with_father
        await register_with_father(bot_id, cfg.bot, cfg.database)

        from src.services.client_history import no_show_loop
        from src.services.reminders import reminder_loop
        from src.services.reporter import daily_report_loop
        task = asyncio.create_task(reminder_loop(app))
        _REMINDER_TASKS.append(task)
        logger.info("Reminder task started")
        task2 = asyncio.create_task(no_show_loop(app))
        _REMINDER_TASKS.append(task2)
        logger.info("No-show task started")
        task3 = asyncio.create_task(daily_report_loop(app))
        _REMINDER_TASKS.append(task3)
        logger.info("Daily report task started")
    except Exception:
        logger.warning("Database not available — bot running without DB", exc_info=True)


async def _on_shutdown(app: Application) -> None:
    for t in _REMINDER_TASKS:
        t.cancel()
    _REMINDER_TASKS.clear()
    from src.database import close_all
    await close_all()


def build_app(bot_id: str) -> Application:
    cfg = load_config(bot_id)
    app = (
        Application.builder()
        .token(cfg.bot.token)
        .post_init(_on_startup)
        .post_shutdown(_on_shutdown)
        .build()
    )
    app.bot_data["_bot_id"] = bot_id
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("health", health))
    app.add_handler(guidance_text_handler)
    app.add_handler(block_handler)
    app.add_handler(unblock_handler)
    app.add_handler(list_blocked_handler)
    app.add_handler(cancel_handler)
    app.add_handler(cancel_callback_handler)
    app.add_handler(booking_callback_handler)
    app.add_handler(MessageHandler(filters.Text(list(MENU_HANDLERS)), on_menu_text))
    app.add_handler(add_service_handler)
    app.add_handler(remove_service_handler)
    app.add_handler(client_handler)
    app.add_handler(my_clients_handler)
    app.add_handler(mark_arrival_handler)
    app.add_handler(client_search_handler)
    app.add_handler(daily_report_handler)
    app.add_handler(backup_handler)
    app.add_handler(unmet_demand_handler)
    app.add_handler(add_employee_handler)
    app.add_handler(remove_employee_handler)
    app.add_handler(list_employees_handler)
    app.add_handler(schedule_handler)
    app.add_handler(help_handler)
    app.add_handler(help_callback_handler)
    app.add_handler(notify_clients_handler)
    app.add_handler(promotion_handler)
    app.add_handler(promotion_callback_handler)
    app.add_handler(non_working_day_handler)
    app.add_handler(non_working_period_handler)
    app.add_handler(working_day_handler)
    app.add_handler(modify_day_handler)
    app.add_handler(list_overrides_handler)
    app.add_handler(delete_override_handler)
    app.add_handler(import_handler)
    app.add_handler(import_callback_handler)
    app.add_handler(import_file_handler)
    app.add_handler(export_handler)
    app.add_handler(template_csv_handler)
    app.add_handler(template_json_handler)
    app.add_handler(import_log_handler)
    app.add_handler(undo_import_handler)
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
    import sys

    if bot_id is None:
        bot_id = sys.argv[1] if len(sys.argv) > 1 else "config"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    try:
        app = build_app(bot_id)
        logger.info("Bot %s starting...", bot_id)
        app.run_polling(stop_signals=[])
    except Exception:
        logger.exception("Bot %s failed to start", bot_id)
        raise


if __name__ == "__main__":
    main()
