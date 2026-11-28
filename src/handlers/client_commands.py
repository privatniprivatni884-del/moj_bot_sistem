from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.config import load_config
from src.handlers.errors import format_error
from src.models.child import Appointment, ClientHistory, Owner
from src.services.currency import format_price

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from telegram import Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def _get_owner_db_id(sm: async_sessionmaker[AsyncSession], owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


async def cmd_client(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    args = context.args
    if args is None or len(args) < 1:
        await update.message.reply_text(
            format_error(
                "Neispravan format.",
                "/klijent <ime ili ID>",
                "/klijent Marko",
            )
        )
        return

    lookup = " ".join(args) if args else ""
    try:
        criteria = ClientHistory.client_telegram_id == int(lookup)
    except ValueError:
        criteria = ClientHistory.client_name.ilike(f"%{lookup}%")

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    if not update.effective_user:
        return
    owner_id = await _get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ClientHistory)
            .where(
                ClientHistory.owner_id == owner_id,
                criteria,
            )
            .order_by(ClientHistory.last_visit.desc().nullslast())
        )
        matches = list(result.scalars().all())

    if not matches:
        await update.message.reply_text("Klijent nije pronađen.")
        return

    if len(matches) > 1:
        lines = [f"🔎 Pronađeno više klijenata za '{lookup}':", ""]
        for i, c in enumerate(matches, start=1):
            tg = f" (ID: {c.client_telegram_id})" if c.client_telegram_id else ""
            lines.append(f"{i}. {c.client_name}{tg} — {c.total_visits} poseta")
        lines += ["", "Upišite /klijent <ID> za tačan profil."]
        await update.message.reply_text("\n".join(lines))
        return

    ch = matches[0]

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    spent_text = await format_price(ch.total_spent, cfg)
    lines = [
        f"📋 Klijent: {ch.client_name}",
        f"📱 Telegram ID: {ch.client_telegram_id or '/'}",
        f"📞 Telefon: {ch.client_phone or '/'}",
        "",
        f"🔄 Poseta: {ch.total_visits}",
        f"💰 Ukupno potrošeno: {spent_text}",
        f"📅 Prva poseta: {ch.first_visit.strftime('%d.%m.%Y') if ch.first_visit else '/'}",
        f"📅 Poslednja poseta: {ch.last_visit.strftime('%d.%m.%Y %H:%M') if ch.last_visit else '/'}",
    ]
    await update.message.reply_text("\n".join(lines))


async def cmd_my_clients(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    if not update.effective_user:
        return
    owner_id = await _get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ClientHistory)
            .where(ClientHistory.owner_id == owner_id)
            .order_by(ClientHistory.last_visit.desc().nullslast())
        )
        clients = list(result.scalars().all())

    if not clients:
        await update.message.reply_text("Još uvek nema klijenata.")
        return

    lines = ["📋 Moji klijenti:", ""]
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    for c in clients:
        spent_text = await format_price(c.total_spent, cfg)
        tg = f" (ID: {c.client_telegram_id})" if c.client_telegram_id else ""
        line = f"• {c.client_name}{tg} — {c.total_visits} poseta ({spent_text})"
        lines.append(line)

    await update.message.reply_text("\n".join(lines))


async def cmd_mark_arrival(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    args = context.args
    if args is None or len(args) < 1:
        await update.message.reply_text(
            format_error(
                "Neispravan format.",
                "/oznaci_dolazak <id_termina>",
                "/oznaci_dolazak 12",
            )
        )
        return

    try:
        apt_id = int(args[0])
    except ValueError:
        await update.message.reply_text("ID mora biti broj.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    if not update.effective_user:
        return
    owner_id = await _get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(Appointment).where(
                Appointment.id == apt_id,
                Appointment.owner_id == owner_id,
            )
        )
        apt = result.scalar_one_or_none()
        if not apt:
            await update.message.reply_text("Termin nije pronađen.")
            return
        if apt.status == "cancelled":
            await update.message.reply_text("Termin je otkazan.")
            return
        if apt.status == "completed":
            await update.message.reply_text("Dolazak je već označen.")
            return

        apt.status = "completed"
        await session.commit()

    await update.message.reply_text(
        f"Dolazak označen za termin {apt.appointment_date.strftime('%d.%m.%Y')} u "
        f"{apt.start_time.strftime('%H:%M')}."
    )


async def cmd_client_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    args = context.args
    if not args:
        await update.message.reply_text(
            format_error(
                "Neispravan format.",
                "/klijent_pretraga <ime>",
                "/klijent_pretraga Marko",
            )
        )
        return

    search_term = " ".join(args) if args else ""
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    if not update.effective_user:
        return
    owner_id = await _get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ClientHistory)
            .where(
                ClientHistory.owner_id == owner_id,
                ClientHistory.client_name.ilike(f"%{search_term}%"),
            )
            .order_by(ClientHistory.last_visit.desc().nullslast())
        )
        clients = list(result.scalars().all())

    if not clients:
        await update.message.reply_text(f"Nema klijenata koji sadrže '{search_term}' u imenu.")
        return

    lines = [f"📋 Rezultati pretrage za '{search_term}':", ""]
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    for c in clients:
        tg = f" (ID: {c.client_telegram_id})" if c.client_telegram_id else ""
        spent_text = await format_price(c.total_spent, cfg)
        lines.append(f"• {c.client_name}{tg} — {c.total_visits} poseta ({spent_text})")
    await update.message.reply_text("\n".join(lines))
