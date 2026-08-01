from __future__ import annotations

import logging
import secrets
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import Employee
from src.services.registry_client import send_event_to_father

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def cmd_add_employee(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    args = context.args
    if len(args) < 1:
        await update.message.reply_text(
            "Koristite: /dodaj_zaposlenog <ime> [telegram_id]\n\n"
            "Telegram ID je broj koji zaposleni može da vam pošalje.\n"
            "On ga dobija tako što napiše /start ovom botu, a vi zatim pošaljete njegov ID."
        )
        return

    name = args[0]
    telegram_id = int(args[1]) if len(args) > 1 and args[1].lstrip("-").isdigit() else None
    invite_code = None
    if telegram_id is None:
        invite_code = secrets.token_urlsafe(24)

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    from src.models.child import Owner

    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        emp = Employee(
            owner_id=owner_obj.id,
            name=name,
            telegram_id=telegram_id,
            invite_code=invite_code,
        )
        session.add(emp)
        await session.commit()

    reply = f"Zaposleni {name} je dodat."

    await send_event_to_father(
        context.bot_data.get("_bot_id", "config"),
        "employee_added",
        {"employee_name": name, "via_invite": telegram_id is None},
    )

    if telegram_id:
        try:
            bot_username = context.bot.username or "SalonLepote_bot"
            bot_name = context.bot.first_name or "Bot"
            bot_link = f"https://t.me/{bot_username}"
            await context.bot.send_message(
                chat_id=telegram_id,
                text=f"🌟 Dobro došli!\n\n"
                     f"Dodati ste kao pružalac usluge — {bot_name}!\n\n"
                     f"👉 {bot_link}\n\n"
                     "Kliknite na link i pokrenite /start da biste videli svoj meni.\n\n"
                     "Ako niste sigurni, ja ću vas provesti kroz meni konfiguracije!",
            )
            reply += "\n\n📨 Obaveštenje poslato zaposlenom."
        except Exception as exc:
            logger.warning(
                "Failed to notify employee %s: %s",
                telegram_id,
                exc,
                exc_info=True,
            )
            reply += (
                "\n\n⚠️ Zaposleni je dodat, ali obaveštenje nije stiglo. "
                "Proverite da li je zaposleni pokrenuo /start kod bota i da li "
                "je Telegram ID tačan."
            )
    else:
        bot_username = context.bot.username or "SalonLepote_bot"
        reply += (
            "\n\n📨 Podelite ovaj link radniku:\n"
            f"https://t.me/{bot_username}?start=zaposleni_{invite_code}"
        )

    reply += (
        "\nSledeći korak: povežite zaposlenog sa uslugama koje pruža.\n"
        "Koristite: /dodaj_uslugu_zaposlenom <id_zaposlenog> <id_usluge>\n\n"
        "Takođe možete:\n"
        "/radno_vreme — podesite radno vreme\n"
        "/pomoc — lista svih komandi"
    )
    await update.message.reply_text(reply)


async def cmd_remove_employee(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    args = context.args
    if not args:
        await update.message.reply_text("Koristite: /ukloni_zaposlenog <id>")
        return

    try:
        emp_id = int(args[0])
    except ValueError:
        await update.message.reply_text("Neispravan ID.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Employee).where(Employee.id == emp_id))
        emp = result.scalar_one_or_none()
        if not emp:
            await update.message.reply_text(f"Zaposleni sa ID {emp_id} nije pronađen.")
            return

        emp.is_active = False
        await session.commit()

    await update.message.reply_text(f"Zaposleni {emp.name} je uklonjen.")


async def cmd_list_employees(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    from src.models.child import Owner

    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        result = await session.execute(
            select(Employee).where(
                Employee.owner_id == owner_obj.id,
                Employee.is_active,
            )
        )
        employees = result.scalars().all()

    if not employees:
        await update.message.reply_text("Nemate registrovanih zaposlenih.")
        return

    lines = ["Vaši zaposleni:"]
    for e in employees:
        tg = f" @{e.telegram_id}" if e.telegram_id else ""
        lines.append(f"• #{e.id} {e.name}{tg}")
    await update.message.reply_text("\n".join(lines))


add_employee_handler = CommandHandler("dodaj_zaposlenog", cmd_add_employee)
remove_employee_handler = CommandHandler("ukloni_zaposlenog", cmd_remove_employee)
list_employees_handler = CommandHandler("lista_zaposlenih", cmd_list_employees)
