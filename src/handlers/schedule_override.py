from __future__ import annotations

import logging
from datetime import date, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from src.config import load_config
from src.decorators import require_owner
from src.handlers.calendar import handle_calendar_callback, start_calendar
from src.models.child import Owner, ScheduleOverride

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

logger = logging.getLogger(__name__)


def _parse_date(raw: str) -> date | None:
    try:
        parts = raw.split("-")
        if len(parts) == 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        parts = raw.split(".")
        if len(parts) == 3:
            return date(int(parts[2]), int(parts[1]), int(parts[0]))
    except (ValueError, IndexError):
        pass
    return None


def _parse_time(raw: str) -> time | None:
    try:
        parts = raw.split(":")
        if len(parts) == 2:
            return time(int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        pass
    return None


async def _get_owner_db_id(sm: async_sessionmaker[AsyncSession], owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


@require_owner
async def cmd_non_working_day(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        context.user_data["calendar_action"] = "non_working_day"
        await start_calendar(
            update, context, mode="single", title="Izaberite neradni dan:"
        )
        return
    d = _parse_date(context.args[0])
    if not d:
        await update.message.reply_text(
            "Neispravan format datuma. Koristite YYYY-MM-DD ili DD.MM.YYYY."
        )
        return
    if d < date.today():
        await update.message.reply_text("Ne možete dodati izuzetak u prošlost.")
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
    reason = " ".join(context.args[1:]) if len(context.args) > 1 else ""
    async with sm() as session:
        existing = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == d,
            )
        )
        existing_ov = existing.scalar_one_or_none()
        if existing_ov:
            existing_ov.is_closed = True
            existing_ov.start_time = None
            existing_ov.end_time = None
            existing_ov.reason = reason
        else:
            session.add(
                ScheduleOverride(
                    owner_id=owner_id,
                    override_date=d,
                    is_closed=True,
                    reason=reason,
                )
            )
        await session.commit()
    reason_text = f" ({reason})" if reason else ""
    await update.message.reply_text(
        f"📅 {d.strftime('%d.%m.%Y')} označen kao neradni dan{reason_text}."
    )


async def _handle_calendar_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if context.user_data.get("calendar_action") == "promo_period":
        from src.handlers.promotion import _pick_promo_period

        await _pick_promo_period(update, context)
        return
    await handle_calendar_callback(update, context)
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if result is None:
        await query.edit_message_text("Otkazano.")
        return
    d = result[0]
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            await query.edit_message_text("Greška: vlasnik nije pronađen.")
            return
    reason = ""
    async with sm() as session:
        existing = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == d,
            )
        )
        existing_ov = existing.scalar_one_or_none()
        if existing_ov:
            existing_ov.is_closed = True
            existing_ov.start_time = None
            existing_ov.end_time = None
            existing_ov.reason = reason
        else:
            session.add(
                ScheduleOverride(
                    owner_id=owner_id, override_date=d, is_closed=True, reason=reason
                )
            )
        await session.commit()
    await query.edit_message_text(f"📅 {d.strftime('%d.%m.%Y')} označen kao neradni dan.")


@require_owner
async def cmd_non_working_period(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await update.message.reply_text(
            "Koristite: /neradni_period <od> <do> (npr. 2026-08-15 2026-08-20)"
        )
        return
    start_date = _parse_date(context.args[0])
    end_date = _parse_date(context.args[1])
    if not start_date or not end_date:
        await update.message.reply_text("Neispravan format datuma.")
        return
    if end_date < start_date:
        await update.message.reply_text("Krajnji datum mora biti posle početnog.")
        return
    if end_date < date.today():
        await update.message.reply_text("Ne možete dodati izuzetak u prošlost.")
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
    reason = " ".join(context.args[2:]) if len(context.args) > 2 else ""
    count = 0
    async with sm() as session:
        current = start_date
        while current <= end_date:
            existing = await session.execute(
                select(ScheduleOverride).where(
                    ScheduleOverride.owner_id == owner_id,
                    ScheduleOverride.override_date == current,
                )
            )
            existing_ov = existing.scalar_one_or_none()
            if existing_ov:
                existing_ov.is_closed = True
                existing_ov.start_time = None
                existing_ov.end_time = None
                existing_ov.reason = reason
            else:
                session.add(
                    ScheduleOverride(
                        owner_id=owner_id,
                        override_date=current,
                        is_closed=True,
                        reason=reason,
                    )
                )
            count += 1
            current += timedelta(days=1)
        await session.commit()
    await update.message.reply_text(
        f"📅 {count} dana ({start_date.strftime('%d.%m.%Y')} — {end_date.strftime('%d.%m.%Y')}) označeno kao neradno."
    )


@require_owner
async def cmd_working_day(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 3:
        await update.message.reply_text(
            "Koristite: /radni_dan <datum> <od> <do> (npr. 2026-08-15 10:00 15:00)"
        )
        return
    d = _parse_date(context.args[0])
    start_t = _parse_time(context.args[1])
    end_t = _parse_time(context.args[2])
    if not d or not start_t or not end_t:
        await update.message.reply_text(
            "Neispravan format. Koristite: /radni_dan YYYY-MM-DD HH:MM HH:MM"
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
        f"📅 {d.strftime('%d.%m.%Y')} označen kao radni dan ({start_t.strftime('%H:%M')} — {end_t.strftime('%H:%M')})."
    )


@require_owner
async def cmd_modify_day(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 3:
        await update.message.reply_text(
            "Koristite: /izmeni_dan <datum> <od> <do> (npr. 2026-08-15 08:00 13:00)"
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


@require_owner
async def cmd_list_overrides(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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
    today = date.today()
    async with sm() as session:
        result = await session.execute(
            select(ScheduleOverride)
            .where(ScheduleOverride.owner_id == owner_id)
            .where(ScheduleOverride.override_date >= today)
            .order_by(ScheduleOverride.override_date)
        )
        overrides = result.scalars().all()
    if not overrides:
        await update.message.reply_text("Nema definisanih izuzetaka rasporeda.")
        return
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
    await update.message.reply_text("\n".join(lines))


@require_owner
async def cmd_delete_override(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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


non_working_day_handler = CommandHandler("neradni_dan", cmd_non_working_day)
non_working_period_handler = CommandHandler("neradni_period", cmd_non_working_period)
working_day_handler = CommandHandler("radni_dan", cmd_working_day)
modify_day_handler = CommandHandler("izmeni_dan", cmd_modify_day)
list_overrides_handler = CommandHandler("raspored_override", cmd_list_overrides)
delete_override_handler = CommandHandler("obrisi_izuzetak", cmd_delete_override)
