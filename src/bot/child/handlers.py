from __future__ import annotations

import logging

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.ext import ContextTypes

import src.bot.child as _child
from src.models.child import Employee, Service
from src.services.auth import UserScope, resolve_scope
from src.services.currency import format_price
from src.services.guidance import resolve_role
from src.services.registry_client import send_event_to_father

logger = logging.getLogger(__name__)

SCOPE_KEY: str = "user_scope"


def build_role_keyboard(lang: str, role: str) -> ReplyKeyboardMarkup:
    from src.commands.registry import registry

    return ReplyKeyboardMarkup(registry.build_menu(lang, role), resize_keyboard=True)


class _MenuHandlers:
    def _map(self) -> dict[str, str]:
        from src.commands.registry import registry

        return registry.menu_inverse()

    def __contains__(self, label: object) -> bool:
        return label in self._map()

    def __iter__(self):
        return iter(self._map())


MENU_HANDLERS = _MenuHandlers()


def _menu_action(text: str) -> str | None:
    from src.commands.registry import registry

    return registry.menu_inverse().get(text)


def _get_scope(update: Update, owner_id: int) -> UserScope:
    user = update.effective_user
    if user is None:
        return UserScope.UNKNOWN
    return resolve_scope(user.id, owner_id=owner_id)


def _store_scope(context: ContextTypes.DEFAULT_TYPE, scope: UserScope) -> None:
    context.user_data[SCOPE_KEY] = scope.value


async def _maybe_start_onboarding(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return
    async with sm() as session:
        result = await session.execute(select(Service).where(Service.owner_id == owner_id).limit(1))
        if result.scalar_one_or_none() is not None:
            return

    from src.handlers.guidance_owner import start_owner_wizard

    await start_owner_wizard(update, context)


async def _activate_employee_invite(
    update: Update, context: ContextTypes.DEFAULT_TYPE, code: str
) -> None:
    sm = context.bot_data.get("_sessionmaker")
    user = update.effective_user
    if not sm or not user:
        return

    async with sm() as session:
        result = await session.execute(select(Employee).where(Employee.invite_code == code))
        emp = result.scalar_one_or_none()
        if not emp:
            logger.warning("Unknown or used employee invite code: %s", code)
            return
        if emp.telegram_id is None:
            emp.telegram_id = user.id
        emp.invite_code = None
        await session.commit()
        employee_name = emp.name

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "employee_invite_activated",
        {"employee_name": employee_name, "telegram_id": user.id},
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = _child.load_config(context.bot_data.get("_bot_id", "config"))
    owner_id = context.bot_data.get("_owner_id") or cfg.bot.owner_id
    scope = _get_scope(update, owner_id)
    _store_scope(context, scope)

    if context.args and context.args[0].startswith("zaposleni_"):
        code = context.args[0][len("zaposleni_") :]
        await _activate_employee_invite(update, context, code)

    role = await resolve_role(update, context)
    from src.commands.languages import get_user_language

    lang = get_user_language(context)
    user = update.effective_user
    name = user.first_name if user else ""

    if role == "owner":
        await update.message.reply_text(
            f"Dobrodošli {name}! (vlasnik)",
            reply_markup=build_role_keyboard(lang, "owner"),
        )
        await _maybe_start_onboarding(update, context)
    elif role == "employee":
        await update.message.reply_text(
            f"Dobrodošli {name}! (zaposleni)",
            reply_markup=build_role_keyboard(lang, "employee"),
        )
    else:
        text = "Dobrodošli! Izaberite opciju:"
        if role == "client":
            from src.handlers.guidance import _append_promotions_text

            text = await _append_promotions_text(context, text, role)
        await update.message.reply_text(
            text,
            reply_markup=build_role_keyboard(lang, "client"),
        )


async def send_language_keyboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.commands.languages import get_user_language

    role = await resolve_role(update, context)
    lang = get_user_language(context)
    text = {"sr": "Meni je promenjen.", "en": "Menu updated."}.get(lang, "Meni je promenjen.")
    await update.message.reply_text(text, reply_markup=build_role_keyboard(lang, role))


async def health(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("OK")


async def show_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cfg = _child.load_config(context.bot_data.get("_bot_id", "config"))
    if not cfg.bot.services:
        await update.message.reply_text("Trenutno nema dostupnih usluga.")
        return
    lines = ["Dostupne usluge:"]
    for s in cfg.bot.services:
        price_s = f" ({await format_price(s.price, cfg)})" if s.price else ""
        lines.append(f"• {s.name} — {s.duration_minutes}min{price_s}")
    await update.message.reply_text("\n".join(lines))


async def show_owner_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from datetime import date

    from src.bot.child.owner_appointments import _owner_appointments_text
    from src.models.child import Appointment

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    owner_id = context.bot_data.get("_owner_db_id")
    if await _owner_appointments_text(sm, owner_id, None) is None:
        await update.message.reply_text("Nema predstojećih termina.")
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
    for a in apts:
        date_str = a.appointment_date.strftime("%d.%m.%Y")
        time_str = a.start_time.strftime("%H:%M")
        name = a.client_name or "nepoznato"
        text = f"📅 {date_str} {time_str}\n👤 {name}"
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("✏️ Izmeni", callback_data=f"edit_sel:{a.id}")]])
        await update.message.reply_text(text, reply_markup=kb)


_OWNER_SUBMENU_TITLE = {
    "termini": "📅 Termini",
    "usluge": "🛠 Usluge",
    "izvestaji": "📊 Izveštaji",
    "podesavanja": "⚙️ Podešavanja",
}

_OWNER_SECTION_BUTTONS = [
    [("👤 Zaposleni", "sub:zaposleni"), ("🗓 Raspored", "sub:raspored")],
    [("📥 Uvoz/Izvoz", "sub:uvoz"), ("🚫 Blokade", "sub:blokade"), ("⚙️ Sistemsko", "sub:sistemsko")],
]


def _owner_back_button(section: str) -> InlineKeyboardMarkup:
    data = f"sub:back:{section}"
    return InlineKeyboardMarkup([[InlineKeyboardButton("← Nazad", callback_data=data)]])


def _termini_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Predstojeći termini", callback_data="sub:termini")],
        [InlineKeyboardButton("📅 Kalendar termina", callback_data="calv_appt:open")],
    ])


def _owner_podesavanja_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(lb, callback_data=cb) for lb, cb in r] for r in _OWNER_SECTION_BUTTONS]
    )


def _owner_categories(section: str) -> list[str]:
    mapping = {
        "termini": ["klijenti"],
        "usluge": ["usluge", "promo"],
        "izvestaji": ["izvestaji", "profil"],
        "zaposleni": ["zaposleni", "lokacije"],
        "raspored": ["raspored"],
        "uvoz": ["uvoz"],
        "blokade": ["blacklist"],
        "sistemsko": ["sistem", "profil"],
    }
    return mapping.get(section, [])


def _owner_commands_text(categories: list[str]) -> str:
    from src.commands.spec_data_child import CHILD_COMMANDS

    lines = []
    for spec in CHILD_COMMANDS:
        if not spec.owner_only:
            continue
        if spec.category not in categories:
            continue
        name = spec.names.get("sr")
        desc = (spec.help.get("sr") or "").split("\n")[0]
        lines.append(f"/{name} — {desc}" if desc else f"/{name}")
    return "\n".join(lines)


async def _show_owner_section(update, context, section: str) -> None:
    text = _owner_commands_text(_owner_categories(section))
    if not text:
        await update.message.reply_text("Nema komandi u ovoj sekciji.")
        return
    title = _OWNER_SUBMENU_TITLE.get(section, section)
    await update.message.reply_text(f"{title}:\n\n{text}")


async def handle_owner_submenu_callback(update, context):
    query = update.callback_query
    if await resolve_role(update, context) != "owner":
        await query.answer("Nedovoljne privilegije.")
        return
    await query.answer()
    section = query.data.split(":", 1)[1]
    if section.startswith("back"):
        origin = section.split(":", 1)[1] if ":" in section else "podesavanja"
        kb = _termini_keyboard() if origin == "termini" else _owner_podesavanja_keyboard()
        title = "📅 Termini:" if origin == "termini" else "⚙️ Podešavanja:"
        await query.edit_message_text(title, reply_markup=kb)
        return
    text = _owner_commands_text(_owner_categories(section))
    title = _OWNER_SUBMENU_TITLE.get(section, section)
    msg = f"{title}:\n\n{text}" if text else "Nema komandi u ovoj sekciji."
    await query.edit_message_text(msg, reply_markup=_owner_back_button(section))


async def show_owner_services_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    lines = ["🛠 Upravljanje uslugama:"]
    services = []
    bot_data = context.bot_data if isinstance(context.bot_data, dict) else {}
    sm = bot_data.get("_sessionmaker")
    owner_id = bot_data.get("_owner_db_id")
    if sm and owner_id:
        async with sm() as session:
            result = await session.execute(
                select(Service)
                .where(Service.owner_id == owner_id, Service.is_active)
                .order_by(Service.name)
            )
            services = result.scalars().all()
    if services:
        cfg = _child.load_config(bot_data.get("_bot_id", "config"))
        lines.append("")
        lines.append("📌 Trenutne usluge:")
        for s in services:
            price_s = f" — {await format_price(s.price, cfg)}" if s.price else ""
            lines.append(f"  • {s.name} (ID: {s.id}) — {s.duration_minutes} min{price_s}")
    else:
        lines.append("")
        lines.append("⚠️ Nema aktivnih usluga.")
    lines.append("")
    lines.append("/lista_usluga — Pregled aktivnih usluga")
    lines.append("/dodaj_usluga <naziv> <min> <cena> — Dodaj uslugu")
    lines.append("/obrisi_usluga <id> — Obriši uslugu")
    lines.append("/neostvareni_zahtevi — Pregled neostvarenih zahteva")
    lines.append("/obavesti_klijente <usluga> — Obavesti klijente")
    lines.append("/promocija <tekst> — Pošalji promociju")
    await update.message.reply_text("\n".join(lines))


async def show_owner_reports(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _show_owner_section(update, context, "izvestaji")


async def show_owner_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "⚙️ Podešavanja:\n\n"
        "👤 Zaposleni:\n"
        "  /dodaj_zaposlenog <ime> [@telegram]\n"
        "  /ukloni_zaposlenog <id>\n"
        "  /lista_zaposlenih\n"
        "  /raspored_zaposlenog <id>\n\n"
        "⚡ Setup:\n"
        "  /setup — vodič za podešavanje\n"
        "  /popunjenost — lista popunjenosti profila (vlasnik + zaposleni)\n\n"
        "📥 Import:\n"
        "  /import — import zaposlenih i rasporeda\n"
        "  /import_termini — import termina\n"
        "  /import_log — istorija importa zaposlenih\n"
        "  /import_termini_log — istorija importa termina\n"
        "  /ponisti_import <id> — poništi import zaposlenih\n"
        "  /ponisti_import_termina <id> — poništi import termina\n\n"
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
    action = _menu_action(update.message.text)
    if action is None:
        return
    if action in ("book", "services"):
        role = await resolve_role(update, context)
        if role == "employee":
            from src.commands.languages import get_user_language

            await update.message.reply_text(
                "Prijavljeni ste kao zaposleni — ovde vidite svoj raspored i termine.\n"
                "Termine za klijente zakazuje vlasnik.",
                reply_markup=build_role_keyboard(get_user_language(context), "employee"),
            )
            return
    if action == "book":
        await _child.show_services_for_booking(update, context)
    elif action == "cancel_apt":
        await _child.show_my_appointments(update, context)
    elif action == "services":
        await _child.show_services(update, context)
    elif action in ("my_appts", "termini"):
        role = await resolve_role(update, context)
        if role == "employee":
            await _child.show_employee_appointments(update, context)
        elif role == "owner":
            if action == "termini":
                await update.message.reply_text("📅 Termini:", reply_markup=_termini_keyboard())
            else:
                await _child.show_owner_appointments(update, context)
        else:
            await _child.show_my_appointments(update, context)
    elif action in ("usluge", "izvestaji"):
        if await resolve_role(update, context) == "owner":
            await _show_owner_section(update, context, action)
    elif action == "podesavanja":
        if await resolve_role(update, context) == "owner":
            await update.message.reply_text(
                "⚙️ Podešavanja:", reply_markup=_owner_podesavanja_keyboard()
            )
    elif action == "my_schedule":
        await _child.show_employee_schedule(update, context)
    elif action == "my_services":
        await _child.show_employee_services(update, context)
