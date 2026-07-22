from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

from src.config import load_config
from src.models.child import Blacklist

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def cmd_block(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    args = context.args
    if len(args) < 1:
        await update.message.reply_text("Koristite: /blokiraj <telegram_id> [razlog]")
        return

    try:
        target_id = int(args[0])
    except ValueError:
        await update.message.reply_text("Neispravan ID. Koristite: /blokiraj <telegram_id> [razlog]")
        return

    reason = " ".join(args[1:]) if len(args) > 1 else ""

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        existing = await session.execute(
            select(Blacklist).where(
                Blacklist.client_telegram_id == target_id,
                Blacklist.is_active,
            )
        )
        if existing.scalar_one_or_none():
            await update.message.reply_text("Korisnik je već blokiran.")
            return

        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        from src.models.child import Owner
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        entry = Blacklist(
            owner_id=owner_obj.id,
            client_telegram_id=target_id,
            client_name=str(target_id),
            reason=reason,
        )
        session.add(entry)
        await session.commit()

    msg = f"Korisnik {target_id} je blokiran."
    if reason:
        msg += f"\nRazlog: {reason}"
    await update.message.reply_text(msg)


async def cmd_unblock(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    args = context.args
    if not args:
        await update.message.reply_text("Koristite: /odblokiraj <telegram_id>")
        return

    try:
        target_id = int(args[0])
    except ValueError:
        await update.message.reply_text("Neispravan ID.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        existing = await session.execute(
            select(Blacklist).where(
                Blacklist.client_telegram_id == target_id,
                Blacklist.is_active,
            )
        )
        entry = existing.scalar_one_or_none()
        if not entry:
            await update.message.reply_text("Korisnik nije blokiran.")
            return

        entry.is_active = False
        await session.commit()

    await update.message.reply_text(f"Korisnik {target_id} je odblokiran.")


async def cmd_list_blocked(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik može da koristi ovu komandu.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        from src.models.child import Owner
        owner = await session.execute(
            select(Owner).where(Owner.telegram_id == cfg.bot.owner_id)
        )
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return

        result = await session.execute(
            select(Blacklist).where(
                Blacklist.owner_id == owner_obj.id,
                Blacklist.is_active,
            )
        )
        entries = result.scalars().all()

    if not entries:
        await update.message.reply_text("Nema blokiranih korisnika.")
        return

    lines = ["Blokirani korisnici:"]
    for e in entries:
        reason = f" — {e.reason}" if e.reason else ""
        lines.append(f"• {e.client_telegram_id}{reason}")
    await update.message.reply_text("\n".join(lines))


block_handler = CommandHandler("blokiraj", cmd_block)
unblock_handler = CommandHandler("odblokiraj", cmd_unblock)
list_blocked_handler = CommandHandler("lista_blokiranih", cmd_list_blocked)
