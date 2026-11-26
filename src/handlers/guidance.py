from __future__ import annotations

import logging
import os

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from src.bot.child.ui_labels import close_markup
from src.config import load_config
from src.father.groq_client import DEFAULT_GROQ_MODEL
from src.handlers.guidance_employee_view import (
    DAY_NAMES_REVERSE,
    show_employee_appointments,
    show_employee_profile,
    show_employee_schedule,
    show_employee_services,
)
from src.models.child import (
    Employee,
    EmployeeSchedule,
    Owner,
    Service,
)
from src.services.guidance import is_guidance_active, resolve_role

__all__ = [
    "show_employee_appointments",
    "show_employee_profile",
    "show_employee_schedule",
    "show_employee_services",
]

logger = logging.getLogger(__name__)


_HELP_ALL_LABEL = {"sr": "📋 Sve komande", "en": "📋 All commands"}


from typing import TypedDict

class HelpMenu(TypedDict):
    title: str
    options: list[tuple[str, str]]


HELP_MENUS: dict[str, HelpMenu] = {
    "owner": {
        "title": "Šta želite da uradite?",
        "options": [
            ("🛠 Usluge", "help:owner:services"),
            ("📅 Termini", "help:owner:appointments"),
            ("📊 Izveštaji", "help:owner:reports"),
            ("⚙️ Podešavanja", "help:owner:settings"),
            ("📋 Sve komande", "help_all"),
        ],
    },
    "employee": {
        "title": "Šta želite?",
        "options": [
            ("🗓 Moj raspored", "help:employee:schedule"),
            ("📅 Moji termini", "help:employee:appointments"),
            ("🛠 Moje usluge", "help:employee:services"),
            ("📋 Sve komande", "help_all"),
        ],
    },
    "client": {
        "title": "Kako vam mogu pomoći?",
        "options": [
            ("📅 Zakaži termin", "help:client:book"),
            ("❌ Otkaži termin", "help:client:cancel"),
            ("📋 Moji termini", "help:client:my_appointments"),
            ("📋 Sve komande", "help_all"),
        ],
    },
}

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
    if not update.message:
        return
    role = await resolve_role(update, context)
    menu = HELP_MENUS.get(role, HELP_MENUS["client"])
    title: str = menu["title"]
    if role == "client":
        title = await _append_promotions_text(context, title, role)
    from src.commands.types import get_user_language

    lang = get_user_language(context)
    buttons = []
    for label, cb in menu["options"]:
        if cb == "help_all":
            label = _HELP_ALL_LABEL.get(lang, _HELP_ALL_LABEL["sr"])
        buttons.append([InlineKeyboardButton(label, callback_data=cb)])
    buttons.extend(list(row) for row in close_markup().inline_keyboard)
    await update.message.reply_text(
        title,
        reply_markup=InlineKeyboardMarkup(buttons),
    )


async def handle_help_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    data = query.data

    if data == "help_close":
        await query.edit_message_text("Pomoć zatvorena.")
        return

    if data == "help_all":
        from src.commands.spec_data import registry
        from src.commands.types import get_user_language

        role = await resolve_role(update, context)
        text = registry.help_text(get_user_language(context), is_owner=role == "owner")
        await query.edit_message_text(text, reply_markup=close_markup())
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
            await query.edit_message_text("Baza nije dostupna.", reply_markup=close_markup())
            return
        async with sm() as session:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            owner = await session.execute(
                select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
            )
            owner_obj = owner.scalar_one_or_none()
            if not owner_obj:
                await query.edit_message_text(
                    "Vlasnik nije pronađen.", reply_markup=close_markup()
                )
                return
            result = await session.execute(select(Service).where(Service.owner_id == owner_obj.id))
            services = result.scalars().all()
        if not services:
            await query.edit_message_text(
                "Nemate definisanih usluga.", reply_markup=close_markup()
            )
            return
        from src.services.currency import format_price

        lines = []
        for s in services:
            price_s = f" ({await format_price(s.price, cfg)})" if s.price else ""
            lines.append(f"{s.id}. {s.name} — {s.duration_minutes}min{price_s}")
        await query.edit_message_text(
            "Vaše usluge:\n" + "\n".join(lines), reply_markup=close_markup()
        )
    elif action == "employees":
        from src.handlers.employees import cmd_list_employees

        if query.message:
            # Create a fake update with the message
            await cmd_list_employees(query.message, context)
    elif action == "appointments":
        from src.bot.child.owner_appointments import _owner_appointments_text

        sm = context.bot_data.get("_sessionmaker")
        if not sm:
            await query.edit_message_text("Baza nije dostupna.", reply_markup=close_markup())
            return
        owner_id = context.bot_data.get("_owner_db_id")
        if not owner_id:
            await query.edit_message_text(
                "Niste prepoznati kao vlasnik.", reply_markup=close_markup()
            )
            return
        text = await _owner_appointments_text(sm, owner_id, None)
        if text is None:
            await query.edit_message_text(
                "Nema predstojećih termina.", reply_markup=close_markup()
            )
            return
        await query.edit_message_text(text, reply_markup=close_markup())
    elif action == "reports":
        from src.bot.child.handlers import _owner_commands_text

        text = _owner_commands_text(["izvestaji", "profil"])
        if not text:
            await query.edit_message_text(
                "Nema komandi u ovoj sekciji.", reply_markup=close_markup()
            )
            return
        await query.edit_message_text(
            "📊 Izveštaji:\n\n" + text, reply_markup=close_markup()
        )
    elif action == "settings":
        await query.edit_message_text(
            "⚙️ Podešavanja:\n\n"
            "/setup — Vodič za podešavanje\n"
            "/profil <naziv> — Učitaj strukturu profila\n"
            "/dodaj_zaposlenog — Dodaj zaposlenog\n"
            "/blokiraj — Blokiraj klijenta\n"
            "/neradni_dan — Postavi neradni dan\n"
            "/import_termini — Import termina\n"
            "/promocija — Pošalji promociju",
            reply_markup=close_markup(),
        )


async def _handle_employee_help_action(
    update: Update, context: ContextTypes.DEFAULT_TYPE, action: str
) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    if action == "schedule":
        sm = context.bot_data.get("_sessionmaker")
        if not sm:
            await query.edit_message_text("Baza nije dostupna.")
            return
        if not update.effective_user:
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
        await show_employee_appointments(update, context)
    elif action == "services":
        await show_employee_services(update, context)


async def _handle_client_help_action(
    update: Update, context: ContextTypes.DEFAULT_TYPE, action: str
) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    if action == "book":
        await query.edit_message_text("Pritisnite 📅 'Zakaži termin' u meniju ispod.")
    elif action == "cancel":
        await query.edit_message_text("Pritisnite ❌ 'Otkaži termin' u meniju ispod.")
    elif action == "my_appointments":
        from src.handlers.cancel import show_my_appointments

        await show_my_appointments(update, context)


HELP_RATE_LIMIT = 5


async def _ai_guidance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data:
        return False
    used = context.user_data.get("_ai_help_count", 0)
    if used >= HELP_RATE_LIMIT:
        return False

    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return False

    if not update.message or not update.message.text:
        return False

    try:
        from groq import AsyncGroq

        text = update.message.text.strip()
        client = AsyncGroq(api_key=api_key)
        response = await client.chat.completions.create(
            model=DEFAULT_GROQ_MODEL,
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
            if context.user_data:
                context.user_data["_ai_help_count"] = used + 1
            if update.message:
                await update.message.reply_text(reply)
            return True
    except Exception:
        logger.warning("AI guidance failed, using fallback", exc_info=True)
    return False


async def handle_guidance_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    from src.handlers.promotion import _handle_promo_value_message

    if await _handle_promo_value_message(update, context):
        return True
    from src.bot.child.startup import handle_bot_answer

    if await handle_bot_answer(update, context):
        return True
    from src.handlers.guidance_owner import handle_wizard_input

    if await handle_wizard_input(update, context):
        return True
    if not is_guidance_active(context):
        return False

    if await _ai_guidance(update, context):
        return True

    return False


help_callback_handler = CallbackQueryHandler(
    handle_help_callback, pattern=r"^help(:|_all|_close)"
)
async def _guidance_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from telegram.ext import ApplicationHandlerStop

    try:
        handled = await handle_guidance_text(update, context)
    except ApplicationHandlerStop:
        raise
    except Exception:
        logger.exception("guidance_text_handler failed")
        return
    if handled:
        raise ApplicationHandlerStop


guidance_text_handler = MessageHandler(filters.TEXT & ~filters.COMMAND, _guidance_guard)
