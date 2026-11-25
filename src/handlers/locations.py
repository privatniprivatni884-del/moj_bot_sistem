from __future__ import annotations

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.models.child import Location

FORMAT_ADD = "Koristite: /dodaj_lokaciju <naziv> [adresa]\nPrimer: /dodaj_lokaciju Salon Bulevar_1"


async def cmd_add_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text(f"Neispravan format. {FORMAT_ADD}")
        return
    name = context.args[0]
    address = " ".join(context.args[1:]) if len(context.args) > 1 else ""
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        existing = await session.execute(
            select(Location).where(
                Location.owner_id == owner_id,
                Location.name == name,
                Location.is_active,
            )
        )
        if existing.scalar_one_or_none():
            await update.message.reply_text(f"Lokacija '{name}' već postoji.")
            return
        session.add(Location(owner_id=owner_id, name=name, address=address, is_active=True))
        await session.commit()
    await update.message.reply_text(f"✅ Lokacija dodata: {name}" + (f" ({address})" if address else ""))


async def cmd_list_locations(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Location).where(Location.owner_id == owner_id, Location.is_active).order_by(Location.name)
        )
        locations = result.scalars().all()
    if not locations:
        await update.message.reply_text(
            "Nema lokacija. Dodajte: /dodaj_lokaciju <naziv> [adresa] (primer: /dodaj_lokaciju Salon Bulevar_1)."
        )
        return
    lines = ["📍 Lokacije:"]
    for loc in locations:
        lines.append(f"• {loc.name}" + (f" — {loc.address}" if loc.address else ""))
    await update.message.reply_text("\n".join(lines))


async def cmd_remove_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Koristite: /obrisi_lokaciju <naziv>\nPrimer: /obrisi_lokaciju Salon")
        return
    name = context.args[0]
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Location).where(
                Location.owner_id == owner_id,
                Location.name == name,
                Location.is_active,
            )
        )
        loc = result.scalar_one_or_none()
        if not loc:
            await update.message.reply_text(f"Lokacija '{name}' ne postoji.")
            return
        loc.is_active = False
        await session.commit()
    await update.message.reply_text(f"✅ Lokacija '{name}' uklonjena.")
