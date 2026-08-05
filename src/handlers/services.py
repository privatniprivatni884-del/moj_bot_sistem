from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.config import load_config
from src.models.child import Owner, Service, UnmetDemand
from src.services.currency import convert_to_base, format_price

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int:
    return load_config(context.bot_data.get("_bot_id", "config")).bot.owner_id


async def _get_owner_db_id(sm: async_sessionmaker[AsyncSession], owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


async def _auto_notify_interested(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    service_name: str,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    notified = 0
    async with sm() as session:
        result = await session.execute(
            select(UnmetDemand).where(
                UnmetDemand.owner_id == owner_id,
                UnmetDemand.detected_service.ilike(service_name),
                UnmetDemand.client_telegram_id.isnot(None),
                UnmetDemand.is_notified.is_(False),
            )
        )
        demands = result.scalars().all()
        for demand in demands:
            try:
                await context.bot.send_message(
                    chat_id=demand.client_telegram_id,
                    text=f"Dobra vest! Salon sada nudi {service_name}.\nZakažite termin: /start",
                )
                demand.is_notified = True
                notified += 1
            except Exception as e:
                logger.warning("Failed to auto-notify client %s: %s", demand.client_telegram_id, e)
        await session.commit()
    return notified


async def cmd_add_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    args = context.args
    if len(args) < 3:
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        await update.message.reply_text(
            f"Koristite: /dodaj_usluga <naziv> <trajanje_min> <cena_{cfg.bot.display_currency}> [opis]"
        )
        return

    name = args[0]
    try:
        duration = int(args[1])
    except ValueError:
        await update.message.reply_text("Trajanje mora biti broj (u minutima).")
        return
    try:
        display_price = float(args[2])
    except ValueError:
        await update.message.reply_text("Cena mora biti broj.")
        return
    description = " ".join(args[3:]) if len(args) > 3 else ""

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    price = await convert_to_base(display_price, cfg)

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen u bazi.")
        return

    async with sm() as session:
        result = await session.execute(
            select(Service).where(
                Service.name == name,
                Service.owner_id == owner_id,
                Service.is_active,
            )
        )
        if result.scalar_one_or_none():
            await update.message.reply_text(f"Usluga '{name}' već postoji.")
            return

        service = Service(
            owner_id=owner_id,
            name=name,
            duration_minutes=duration,
            price=price,
            description=description,
            is_active=True,
        )
        session.add(service)
        await session.commit()

    notified = await _auto_notify_interested(sm, owner_id, name, context)

    service_id = service.id
    msg = (
        f"Usluga dodata:\n📌 {name} (ID: {service_id})\n⏱ {duration} min\n"
        f"💰 {await format_price(price, cfg)}"
    )
    if notified:
        msg += f"\n\nObavešteno {notified} klijenata koji su tražili ovu uslugu."
    await update.message.reply_text(msg)


async def cmd_remove_service(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    args = context.args
    if len(args) < 1:
        await update.message.reply_text("Koristite: /obrisi_usluga <id_usluge>")
        return

    try:
        service_id = int(args[0])
    except ValueError:
        await update.message.reply_text("ID mora biti broj.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen u bazi.")
        return

    async with sm() as session:
        result = await session.execute(
            select(Service).where(
                Service.id == service_id,
                Service.owner_id == owner_id,
                Service.is_active,
            )
        )
        service = result.scalar_one_or_none()
        if not service:
            await update.message.reply_text("Usluga nije pronađena.")
            return

        service.is_active = False
        await session.commit()

    await update.message.reply_text(f"Usluga '{service.name}' je obrisana.")


async def cmd_list_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen u bazi.")
        return

    async with sm() as session:
        result = await session.execute(
            select(Service)
            .where(Service.owner_id == owner_id, Service.is_active)
            .order_by(Service.name)
        )
        services = result.scalars().all()

    if not services:
        await update.message.reply_text("Nema aktivnih usluga.")
        return

    lines = ["🛠 Aktivne usluge:", ""]
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    for i, s in enumerate(services, start=1):
        price_s = f" — {await format_price(s.price, cfg)}" if s.price else ""
        lines.append(f"{i}. {s.name} (ID: {s.id}) — {s.duration_minutes} min{price_s}")
    await update.message.reply_text("\n".join(lines))


add_service_handler = CommandHandler("dodaj_usluga", cmd_add_service)
remove_service_handler = CommandHandler("obrisi_usluga", cmd_remove_service)
list_services_handler = CommandHandler("lista_usluga", cmd_list_services)
