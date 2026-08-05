from __future__ import annotations

import logging
import os
from typing import Any, Coroutine

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from src.config import load_config
from src.models.child import (
    Appointment,
    Employee,
    EmployeeSchedule,
    EmployeeService,
    Owner,
    Service,
)
from src.services.guidance import is_guidance_active, resolve_role

logger = logging.getLogger(__name__)

HELP_MENUS = {
    "owner": {
        "title": "Šta želite da uradite?",
        "options": [
            ("📋 Usluge", "help:owner:services"),
            ("👥 Zaposleni", "help:owner:employees"),
            ("🗓 Termini", "help:owner:appointments"),
            ("⚙️ Podešavanja", "help:owner:settings"),
        ],
    },
    "employee": {
        "title": "Šta želite?",
        "options": [
            ("🗓 Moj raspored", "help:employee:schedule"),
            ("📅 Moji termini", "help:employee:appointments"),
            ("🛠 Moje usluge", "help:employee:services"),
        ],
    },
    "client": {
        "title": "Kako vam mogu pomoći?",
        "options": [
            ("📅 Zakaži termin", "help:client:book"),
            ("❌ Otkaži termin", "help:client:cancel"),
            ("📋 Moji termini", "help:client:my_appointments"),
        ],
    },
}

DAY_NAMES_REVERSE = {0: "pon", 1: "uto", 2: "sre", 3: "čet", 4: "pet", 5: "sub", 6: "ned"}


async def _append_promotions_text(context, text: str, role: str) -> str:
    if role != "client":
        return text
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return text
    from src.handlers.promotion import _get_active_promotions

    promos = await _get_active_promotions(sm, owner_id)
    if not promos:
        return text
    lines = ["", "📢 AKTIVNE PROMOCIJE:", ""]
    for p in promos:
        period = f"{p.start_date.strftime('%d.%m')} — {p.end_date.strftime('%d.%m')}"
        lines.append(f"• {p.title} ({period})")
    return text + "\n".join(lines)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    role = await resolve_role(update, context)
    menu = HELP_MENUS.get(role, HELP_MENUS["client"])
    title = menu["title"]
    if role == "client":
        title = await _append_promotions_text(context, title, role)
    buttons = [[InlineKeyboardButton(label, callback_data=cb)] for label, cb in menu["options"]]
    buttons.append([InlineKeyboardButton("❌ Zatvori", callback_data="help_close")])
    await update.message.reply_text(
        title,
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def handle_help_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    if data == "help_close":
        await query.edit_message_text("Pomoć zatvorena.")
        return

    parts = data.split(":", 2)
    if len(parts) != 3:
        return
    _, role, action = parts

    if role == "owner":
        await _handle_owner_help_action(query, context, action)
    elif role == "employee":
        await _handle_employee_help_action(update, context, action)
    elif role == "client":
        await _handle_client_help_action(update, context, action)


async def _handle_owner_help_action(query, context: ContextTypes.DEFAULT_TYPE, action: str) -> None:
    if action == "services":
        sm = context.bot_data.get("_sessionmaker")
        if not sm:
            await query.edit_message_text("Baza nije dostupna.")
            return
        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await query.edit_message_text("Vlasnik nije pronađen.")
                return
            result = await session.execute(select(Service).where(Service.owner_id == owner_obj.id))
            services = result.scalars().all()
        if not services:
            await query.edit_message_text("Nemate definisanih usluga.")
            return
        from src.services.currency import format_price

        lines = []
        for s in services:
            price_s = f" ({await format_price(s.price, cfg)})" if s.price else ""
            lines.append(f"{s.id}. {s.name} — {s.duration_minutes}min{price_s}")
        await query.edit_message_text("Vaše usluge:\n" + "\n".join(lines))
    elif action == "employees":
        from src.handlers.employees import cmd_list_employees

        await cmd_list_employees(query.message, context)
    elif action == "appointments":
        from datetime import date

        sm = context.bot_data.get("_sessionmaker")
        if not sm:
            await query.edit_message_text("Baza nije dostupna.")
            return
        owner_id = context.bot_data.get("_owner_db_id")
        if not owner_id:
            await query.edit_message_text("Niste prepoznati kao vlasnik.")
            return
        async with sm() as session:
            result = await session.execute(
                select(Appointment)
                .where(Appointment.owner_id == owner_id)
                .where(Appointment.appointment_date >= date.today())
                .where(Appointment.status == "confirmed")
                .order_by(Appointment.appointment_date, Appointment.start_time)
            )
            apts = result.scalars().all()
        if not apts:
            await query.edit_message_text("Nema predstojećih termina.")
            return
        lines = ["📋 Predstojeći termini:", ""]
        for a in apts:
            d = a.appointment_date.strftime("%d.%m.%Y")
            t = a.start_time.strftime("%H:%M")
            lines.append(f"• {d} {t} — {a.client_name}")
        await query.edit_message_text("\n".join(lines))
    elif action == "settings":
        await query.edit_message_text(
            "⚙️ Podešavanja:\n\n"
            "/setup — Vodič za podešavanje\n"
            "/profil <naziv> — Učitaj strukturu profila\n"
            "/dodaj_zaposlenog — Dodaj zaposlenog\n"
            "/blokiraj — Blokiraj klijenta\n"
            "/neradni_dan — Postavi neradni dan\n"
            "/import_termini — Import termina\n"
            "/backup — Backup baze\n"
            "/promocija — Pošalji promociju"
        )


async def _handle_employee_help_action(
    update: Update, context: ContextTypes.DEFAULT_TYPE, action: str
) -> None:
    query = update.callback_query
    if action == "schedule":
        sm = context.bot_data.get("_sessionmaker")
        if not sm:
            await query.edit_message_text("Baza nije dostupna.")
            return
        async with sm() as session:
            emp = await session.execute(
                select(Employee).where(
                    Employee.telegram_id == update.effective_user.id, Employee.is_active
                )
            )
            emp_obj = emp.scalars().first()
            if not emp_obj:
                await query.edit_message_text("Niste prepoznati kao zaposleni.")
                return
            rows = await session.execute(
                select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp_obj.id)
            )
            entries = rows.scalars().all()
        if not entries:
            await query.edit_message_text(
                f"Raspored za {emp_obj.name}:\nNema definisanog rasporeda — koristi se globalni."
            )
            return
        lines = [f"Raspored za {emp_obj.name}:"]
        for e in entries:
            day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
            s = (
                e.start_time.strftime("%H:%M")
                if hasattr(e.start_time, "strftime")
                else str(e.start_time)
            )
            es = (
                e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
            )
            lines.append(f"  {day_name}: {s} — {es}")
        await query.edit_message_text("\n".join(lines))
    elif action == "appointments":
        from src.handlers.cancel import show_my_appointments

        await show_my_appointments(update, context)
    elif action == "services":
        await show_employee_services(update, context)


async def _handle_client_help_action(
    update: Update, context: ContextTypes.DEFAULT_TYPE, action: str
) -> None:
    query = update.callback_query
    if action == "book":
        await query.edit_message_text("Pošaljite /start da započnete zakazivanje.")
    elif action == "cancel":
        await query.edit_message_text("Pošaljite /otkazi da otkažete termin.")
    elif action == "my_appointments":
        from src.handlers.cancel import show_my_appointments

        await show_my_appointments(update, context)


HELP_RATE_LIMIT = 5


async def _ai_guidance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    used = context.user_data.get("_ai_help_count", 0)
    if used >= HELP_RATE_LIMIT:
        return False

    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return False

    try:
        from groq import AsyncGroq

        text = update.message.text.strip()
        client = AsyncGroq(api_key=api_key)
        response = await client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Ti si asistent za vlasnike malih biznisa koji koriste Telegram "
                        "bot za upravljanje terminima. Odgovori kratko i konkretno na "
                        "srpskom. Ako ne razumeš pitanje, ponudi da pokreneš /setup "
                        "ili /help. Maksimalno 3 rečenice."
                    ),
                },
                {"role": "user", "content": text},
            ],
            temperature=0.3,
            max_tokens=200,
        )
        reply = response.choices[0].message.content or ""
        if reply:
            context.user_data["_ai_help_count"] = used + 1
            await update.message.reply_text(reply)
            return True
    except Exception:
        logger.warning("AI guidance failed, using fallback", exc_info=True)
    return False


async def handle_guidance_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.handlers.promotion import _handle_promo_value_message

    if await _handle_promo_value_message(update, context):
        return
    from src.bot.child.startup import handle_bot_answer

    if await handle_bot_answer(update, context):
        return
    from src.handlers.guidance_owner import handle_wizard_input

    if await handle_wizard_input(update, context):
        return
    if not is_guidance_active(context):
        return

    if await _ai_guidance(update, context):
        return

    await update.message.reply_text(
        "Nisam razumeo. Koristi /help za listu komandi ili /setup za podešavanje."
    )


help_handler = CommandHandler("help", cmd_help)
help_callback_handler = CallbackQueryHandler(handle_help_callback, pattern=r"^help:")
guidance_text_handler = MessageHandler(filters.TEXT & ~filters.COMMAND, handle_guidance_text)


async def show_employee_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        rows = await session.execute(
            select(EmployeeSchedule).where(EmployeeSchedule.employee_id == emp_obj.id)
        )
        entries = rows.scalars().all()
    if not entries:
        await update.message.reply_text(
            f"Raspored za {emp_obj.name}:\nNema definisanog rasporeda — koristi se globalni."
        )
        return
    lines = [f"Raspored za {emp_obj.name}:"]
    for e in entries:
        day_name = DAY_NAMES_REVERSE.get(e.day_of_week, str(e.day_of_week))
        s = (
            e.start_time.strftime("%H:%M")
            if hasattr(e.start_time, "strftime")
            else str(e.start_time)
        )
        es = e.end_time.strftime("%H:%M") if hasattr(e.end_time, "strftime") else str(e.end_time)
        lines.append(f"  {day_name}: {s} — {es}")
    await update.message.reply_text("\n".join(lines))


async def show_employee_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from datetime import date

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await update.message.reply_text("Niste prepoznati kao zaposleni.")
            return
        result = await session.execute(
            select(Appointment)
            .where(
                Appointment.employee_id == emp_obj.id,
                Appointment.status == "confirmed",
                Appointment.appointment_date >= date.today(),
            )
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        await update.message.reply_text("Nemate predstojećih termina.")
        return
    lines = ["📅 Vaši termini:", ""]
    for a in apts:
        lines.append(
            f"• {a.appointment_date.strftime('%d.%m.%Y')} "
            f"{a.start_time.strftime('%H:%M')} — {a.client_name}"
        )
    await update.message.reply_text("\n".join(lines))


async def show_employee_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    def _reply(text: str) -> Coroutine[Any, Any, Message | None]:
        if update.callback_query:
            return update.callback_query.edit_message_text(text)
        return update.message.reply_text(text)

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await _reply("Baza nije dostupna.")
        return
    async with sm() as session:
        emp = await session.execute(
            select(Employee).where(
                Employee.telegram_id == update.effective_user.id, Employee.is_active
            )
        )
        emp_obj = emp.scalars().first()
        if not emp_obj:
            await _reply("Niste prepoznati kao zaposleni.")
            return
        emp_name = emp_obj.name
        result = await session.execute(
            select(Service)
            .join(EmployeeService, EmployeeService.service_id == Service.id)
            .where(EmployeeService.employee_id == emp_obj.id, Service.is_active)
            .order_by(Service.name)
        )
        services = result.scalars().all()
    if not services:
        await _reply(
            f"Vaše usluge:\n{emp_name} — trenutno nemate definisane usluge."
        )
        return
    lines = [f"Vaše usluge ({emp_name}):"]
    for s in services:
        lines.append(f"  • {s.name} — {s.duration_minutes}min")
    await _reply("\n".join(lines))
