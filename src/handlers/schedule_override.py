from __future__ import annotations

import logging
from datetime import date, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import delete, select

from src.config import load_config
from src.decorators import require_owner
from src.handlers.calendar import start_calendar, start_view_calendar
from src.models.child import Appointment, ClientHistory, Owner, ScheduleOverride

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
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


async def _apply_period(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    start_date: date,
    end_date: date,
    reason: str,
) -> int:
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
    return count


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


async def _set_working_day(
    sm: async_sessionmaker[AsyncSession],
    owner_id: int,
    d: date,
    start_t: time,
    end_t: time,
) -> None:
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
        return result.scalars().all()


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
    query = update.callback_query
    try:
        d = date.fromisoformat(iso_date)
    except ValueError:
        await query.edit_message_text("Neispravan datum.")
        return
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
    token = context.user_data.get("calview_token", "")
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("◀️ Nazad", callback_data=f"calv:{token}:back"),
                InlineKeyboardButton("❌ Zatvori", callback_data=f"calv:{token}:close"),
            ]
        ]
    )
    await query.edit_message_text("\n".join(lines), reply_markup=kb)


async def _handle_override_text_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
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
    token = context.user_data.get("calview_token", "")
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("◀️ Nazad", callback_data=f"calv:{token}:back"),
                InlineKeyboardButton("❌ Zatvori", callback_data=f"calv:{token}:close"),
            ]
        ]
    )
    await query.edit_message_text("\n".join(lines), reply_markup=kb)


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
