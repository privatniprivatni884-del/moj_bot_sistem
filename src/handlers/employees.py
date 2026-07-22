from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import Employee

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
        await update.message.reply_text("Koristite: /dodaj_zaposlenog <ime> [@telegram_id]")
        return

    name = args[0]
    telegram_id = int(args[1]) if len(args) > 1 else None

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    from src.models.child import Owner
    async with sm() as session:
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        emp = Employee(
            owner_id=owner_obj.id,
            name=name,
            telegram_id=telegram_id,
        )
        session.add(emp)
        await session.commit()

    await update.message.reply_text(f"Zaposleni {name} je dodat.")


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
        result = await session.execute(
            select(Employee).where(Employee.id == emp_id)
        )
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
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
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
