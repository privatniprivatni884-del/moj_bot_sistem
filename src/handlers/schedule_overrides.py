from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from src.config import load_config
from src.handlers.calendar import start_view_calendar
from src.handlers.errors import format_error
from src.models.child import ScheduleOverride
from src.services.schedule_override_core import (
    _get_owner_db_id,
    _parse_date,
    _parse_time,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def cmd_modify_day(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if context.args is None or len(context.args) < 3:
        await update.message.reply_text(
            format_error(
                "Neispravan format.",
                "/izmeni_dan <datum> <od> <do> (npr. 2026-08-15 08:00 13:00)",
                "/izmeni_dan 2026-08-15 08:00 13:00",
            )
        )
        return
    d = _parse_date(context.args[0])
    start_t = _parse_time(context.args[1])
    end_t = _parse_time(context.args[2])
    if not d or not start_t or not end_t:
        await update.message.reply_text(
            "Neispravan format. Koristite: /izmeni_dan YYYY-MM-DD HH:MM HH:MM"
        )
        return
    if d < date.today():
        await update.message.reply_text("Ne možete dodati izuzetak u prošlost.")
        return
    if start_t >= end_t:
        await update.message.reply_text("Početak mora biti pre kraja.")
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return
    async with sm() as session:
        existing = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == d,
            )
        )
        existing_ov = existing.scalar_one_or_none()
        if existing_ov:
            existing_ov.is_closed = False
            existing_ov.start_time = start_t
            existing_ov.end_time = end_t
        else:
            session.add(
                ScheduleOverride(
                    owner_id=owner_id,
                    override_date=d,
                    is_closed=False,
                    start_time=start_t,
                    end_time=end_t,
                )
            )
        await session.commit()
    await update.message.reply_text(
        f"📅 Radno vreme za {d.strftime('%d.%m.%Y')} izmenjeno na {start_t.strftime('%H:%M')} — {end_t.strftime('%H:%M')}."
    )


async def _fetch_overrides(
    sm: async_sessionmaker[AsyncSession], owner_id: int
) -> list:
    today = date.today()
    async with sm() as session:
        result = await session.execute(
            select(ScheduleOverride)
            .where(ScheduleOverride.owner_id == owner_id)
            .where(ScheduleOverride.override_date >= today)
            .order_by(ScheduleOverride.override_date)
        )
        return list(result.scalars().all())


async def cmd_list_overrides(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return
    overrides = await _fetch_overrides(sm, owner_id)
    if not overrides:
        await update.message.reply_text("Nema definisanih izuzetaka rasporeda.")
        return
    marked = {
        ov.override_date: ("🔴" if ov.is_closed else "🟢") for ov in overrides
    }
    await start_view_calendar(
        update,
        context,
        title="📅 Izuzeci rasporeda — izaberite dan za detalj:",
        marked=marked,
    )


async def _handle_override_detail(
    update: Update, context: ContextTypes.DEFAULT_TYPE, iso_date: str
) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    try:
        d = date.fromisoformat(iso_date)
    except ValueError:
        if query.message:
            await query.edit_message_text("Neispravan datum.")
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        if query.message:
            await query.edit_message_text("Greška: baza nije dostupna.")
        return
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            if query.message:
                await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return
    async with sm() as session:
        result = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == d,
            )
        )
        ov = result.scalar_one_or_none()
    d_str = d.strftime("%d.%m.%Y")
    if not ov:
        lines = [f"📅 {d_str}", "Nema izuzetka za ovaj dan."]
    elif ov.is_closed:
        reason = f" ({ov.reason})" if ov.reason else ""
        lines = [f"🔴 {d_str}", f"NE RADI{reason}"]
    else:
        start_s = ov.start_time.strftime("%H:%M") if ov.start_time else "?"
        end_s = ov.end_time.strftime("%H:%M") if ov.end_time else "?"
        lines = [f"🟢 {d_str}", f"Radno vreme: {start_s} — {end_s}"]
    token = context.user_data.get("calview_token", "") if context.user_data else ""
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("◀️ Nazad", callback_data=f"calv:{token}:back"),
                InlineKeyboardButton("❌ Zatvori", callback_data=f"calv:{token}:close"),
            ]
        ]
    )
    if query.message:
        await query.edit_message_text("\n".join(lines), reply_markup=kb)


async def _handle_override_text_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        if query.message:
            await query.edit_message_text("Greška: baza nije dostupna.")
        return
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            if query.message:
                await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return
    overrides = await _fetch_overrides(sm, owner_id)
    if not overrides:
        lines = ["📅 Izuzeci rasporeda:", "", "Nema definisanih izuzetaka."]
    else:
        lines = ["📅 Izuzeci rasporeda:", ""]
        for ov in overrides:
            d_str = ov.override_date.strftime("%d.%m.%Y")
            if ov.is_closed:
                reason = f" ({ov.reason})" if ov.reason else ""
                lines.append(f"• {d_str} — NE RADI{reason}")
            else:
                start_s = ov.start_time.strftime("%H:%M") if ov.start_time else "?"
                end_s = ov.end_time.strftime("%H:%M") if ov.end_time else "?"
                lines.append(f"• {d_str} — {start_s} — {end_s}")
    token = context.user_data.get("calview_token", "") if context.user_data else ""
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("◀️ Nazad", callback_data=f"calv:{token}:back"),
                InlineKeyboardButton("❌ Zatvori", callback_data=f"calv:{token}:close"),
            ]
        ]
    )
    if query.message:
        await query.edit_message_text("\n".join(lines), reply_markup=kb)


async def cmd_delete_override(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text("Koristite: /obrisi_izuzetak <datum>")
        return
    d = _parse_date(context.args[0])
    if not d:
        await update.message.reply_text("Neispravan format datuma.")
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return
    async with sm() as session:
        await session.execute(
            delete(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == d,
            )
        )
        await session.commit()
    await update.message.reply_text(f"Izuzetak za {d.strftime('%d.%m.%Y')} obrisan.")
