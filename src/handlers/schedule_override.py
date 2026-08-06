from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.config import load_config
from src.decorators import require_owner
from src.handlers.calendar import start_calendar
from src.handlers.schedule_overrides import (
    delete_override_handler,
    list_overrides_handler,
    modify_day_handler,
)
from src.models.child import Appointment, ClientHistory, ScheduleOverride
from src.services.schedule_override_core import (
    _apply_period,
    _get_owner_db_id,
    _parse_date,
    _parse_time,
    _set_working_day,
)

__all__ = ["delete_override_handler", "list_overrides_handler", "modify_day_handler"]

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from telegram import Update
from telegram.ext import CommandHandler, ContextTypes

logger = logging.getLogger(__name__)


async def _notify_clients_about_period(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    start_date: date,
    end_date: date,
    reason: str,
    context: ContextTypes.DEFAULT_TYPE,
) -> int:
    notified = 0
    period_str = f"{start_date.strftime('%d.%m.%Y')} — {end_date.strftime('%d.%m.%Y')}"
    reason_text = f" ({reason})" if reason else ""
    message = (
        f"📢 Obaveštenje: salon neće raditi od {period_str}{reason_text}.\n"
        "Planirajte svoje termine unapred. Za zakazivanje: /start"
    )
    client_ids: set[int] = set()
    async with sm() as session:
        for model in (Appointment, ClientHistory):
            result = await session.execute(
                select(model.client_telegram_id)
                .where(model.owner_id == owner_id)
                .where(model.client_telegram_id.isnot(None))
                .distinct()
            )
            client_ids.update(result.scalars().all())
    for cid in client_ids:
        try:
            await context.bot.send_message(chat_id=cid, text=message)
            notified += 1
        except Exception as e:
            logger.warning("Failed to notify client %s: %s", cid, e)
    return notified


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
    if not context.args:
        context.user_data["calendar_action"] = "non_working_period"
        await start_calendar(
            update,
            context,
            mode="range",
            title="Izaberite period (početak i kraj):",
            min_days=2,
            max_days=2,
        )
        return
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
    count = await _apply_period(sm, owner_id, start_date, end_date, reason)
    notified = await _notify_clients_about_period(
        sm, owner_id, start_date, end_date, reason, context
    )
    msg = f"📅 {count} dana ({start_date.strftime('%d.%m.%Y')} — {end_date.strftime('%d.%m.%Y')}) označeno kao neradno."
    if reason:
        msg += f"\nRazlog: {reason}"
    if notified:
        msg += f"\n\nObavešteno {notified} klijenata."
    await update.message.reply_text(msg)


async def _handle_period_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if not result or len(result) < 2:
        await query.edit_message_text("Otkazano.")
        return
    start_date, end_date = result[0], result[-1]
    context.user_data["_np_pending"] = {"start": start_date, "end": end_date}
    context.user_data["_await_schedule_input"] = "non_working_period_reason"
    await query.edit_message_text(
        f"📅 Period: {start_date.strftime('%d.%m.%Y')} — {end_date.strftime('%d.%m.%Y')}\n\n"
        "Unesite razlog (npr. kolektivni odmor) ili '-' za bez razloga."
    )


@require_owner
async def cmd_working_day(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        context.user_data["calendar_action"] = "working_day"
        await start_calendar(
            update,
            context,
            mode="single",
            title="Izaberite datum:",
            min_days=1,
            max_days=1,
        )
        return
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
    await _set_working_day(sm, owner_id, d, start_t, end_t)
    await update.message.reply_text(
        f"📅 {d.strftime('%d.%m.%Y')} označen kao radni dan ({start_t.strftime('%H:%M')} — {end_t.strftime('%H:%M')})."
    )


async def _handle_working_day_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if "calendar_result" not in context.user_data:
        return
    result = context.user_data.pop("calendar_result")
    context.user_data.pop("calendar_action", None)
    if not result:
        await query.edit_message_text("Otkazano.")
        return
    context.user_data["_wd_pending_date"] = result[0]
    context.user_data["_await_schedule_input"] = "working_day_time"
    await query.edit_message_text(
        f"📅 Datum: {result[0].strftime('%d.%m.%Y')}\n\n"
        "Pošaljite vreme od i do (npr. 10:00 15:00)."
    )


async def handle_schedule_time_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    mode = context.user_data.get("_await_schedule_input")
    if mode == "working_day_time":
        return await _handle_working_day_time(update, context)
    if mode == "non_working_period_reason":
        return await _handle_period_reason(update, context)
    return False


async def _handle_working_day_time(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    d = context.user_data.get("_wd_pending_date")
    if not d:
        context.user_data.pop("_await_schedule_input", None)
        return False
    raw = (update.message.text or "").strip()
    parts = raw.split()
    start_t = _parse_time(parts[0]) if len(parts) > 0 else None
    end_t = _parse_time(parts[1]) if len(parts) > 1 else None
    if len(parts) != 2 or not start_t or not end_t:
        await update.message.reply_text(
            "Neispravan format vremena. Koristite: HH:MM HH:MM (npr. 10:00 15:00)."
        )
        return True
    if start_t >= end_t:
        await update.message.reply_text("Početak mora biti pre kraja.")
        return True
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return True
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return True
    await _set_working_day(sm, owner_id, d, start_t, end_t)
    context.user_data.pop("_await_schedule_input", None)
    context.user_data.pop("_wd_pending_date", None)
    await update.message.reply_text(
        f"📅 {d.strftime('%d.%m.%Y')} označen kao radni dan ({start_t.strftime('%H:%M')} — {end_t.strftime('%H:%M')})."
    )
    return True


async def _handle_period_reason(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    pending = context.user_data.get("_np_pending")
    if not pending:
        context.user_data.pop("_await_schedule_input", None)
        return False
    raw = (update.message.text or "").strip()
    reason = "" if raw == "-" else raw[:200]
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    if not sm:
        await update.message.reply_text("Greška: baza nije dostupna.")
        return True
    if not owner_id:
        owner_id = await _get_owner_db_id(sm, cfg.bot.owner_id)
        if not owner_id:
            await update.message.reply_text("Greška: vlasnik nije pronađen.")
            return True
    start_date, end_date = pending["start"], pending["end"]
    count = await _apply_period(sm, owner_id, start_date, end_date, reason)
    notified = await _notify_clients_about_period(
        sm, owner_id, start_date, end_date, reason, context
    )
    context.user_data.pop("_await_schedule_input", None)
    context.user_data.pop("_np_pending", None)
    msg = f"📅 {count} dana ({start_date.strftime('%d.%m.%Y')} — {end_date.strftime('%d.%m.%Y')}) označeno kao neradno."
    if reason:
        msg += f"\nRazlog: {reason}"
    if notified:
        msg += f"\n\nObavešteno {notified} klijenata."
    await update.message.reply_text(msg)
    return True


non_working_day_handler = CommandHandler("neradni_dan", cmd_non_working_day)
non_working_period_handler = CommandHandler("neradni_period", cmd_non_working_period)
working_day_handler = CommandHandler("radni_dan", cmd_working_day)
