from __future__ import annotations

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

import src.bot.child as _child
from src.bot.child.owner_menus import _owner_command_keyboard
from src.models.child import Service
from src.services.currency import format_price

_OWNER_SUBMENU_TITLE = {
    "termini": "📅 Termini",
    "usluge": "🛠 Usluge",
    "izvestaji": "📊 Izveštaji",
    "podesavanja": "⚙️ Podešavanja",
}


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
    kb = _owner_command_keyboard(section)
    if kb is None:
        await update.message.reply_text("Nema komandi u ovoj sekciji.")
        return
    title = _OWNER_SUBMENU_TITLE.get(section, section)
    await update.message.reply_text(f"{title}:", reply_markup=kb)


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
