from __future__ import annotations

from datetime import date

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.handlers.calendar import start_view_calendar
from src.models.child import Appointment, Employee

_STATUS_MARK = {
    "confirmed": "🔴",
    "completed": "🟢",
}

_MARK_PRIORITY = {"confirmed": 0, "completed": 1}


async def start_appointment_calendar(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        query = getattr(update, "callback_query", None)
        if query is not None:
            await query.edit_message_text("Greška: baza nije dostupna.")
        elif update.message is not None:
            await update.message.reply_text("Greška: baza nije dostupna.")
        return
    today = date.today()
    async with sm() as session:
        result = await session.execute(
            select(Appointment).where(
                Appointment.owner_id == owner_id,
                Appointment.appointment_date >= today.replace(day=1),
                Appointment.status.in_(["confirmed", "pending"]),
            )
        )
        apts = result.scalars().all()

    best: dict[date, str] = {}
    for a in apts:
        status = a.status
        prio = _MARK_PRIORITY.get(status, 0)
        cur = best.get(a.appointment_date)
        if cur is None or prio < _MARK_PRIORITY.get(cur, 0):
            best[a.appointment_date] = status
    marked = {d: _STATUS_MARK.get(s, "🔴") for d, s in best.items()}

    await start_view_calendar(
        update,
        context,
        title="📅 Kalendar termina — izaberite dan:",
        marked=marked,
        view_type="appointments",
    )


async def handle_appointment_day_detail(
    update: Update, context: ContextTypes.DEFAULT_TYPE, iso_date: str
) -> None:
    query = update.callback_query
    if not query:
        return
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        await query.edit_message_text("Greška: baza nije dostupna.")
        return
    try:
        d = date.fromisoformat(iso_date)
    except ValueError:
        await query.edit_message_text("Neispravan datum.")
        return
    async with sm() as session:
        result = await session.execute(
            select(Appointment).where(
                Appointment.owner_id == owner_id,
                Appointment.appointment_date == d,
                Appointment.status.in_(["confirmed", "pending"]),
            ).order_by(Appointment.start_time)
        )
        apts = result.scalars().all()
        emp_ids = {a.employee_id for a in apts if a.employee_id is not None}
        emp_names: dict[int, str] = {}
        if emp_ids:
            emps = await session.execute(select(Employee).where(Employee.id.in_(emp_ids)))
            emp_names = {e.id: e.name for e in emps.scalars().all()}

    token = context.user_data.get("calview_token", "") if context.user_data else ""
    if not apts:
        from src.bot.child.ui_labels import BUTTON_LABELS

        lines = [f"📅 {d.strftime('%d.%m.%Y')}", "Nema termina za ovaj dan."]
        buttons = [
            [
                InlineKeyboardButton(BUTTON_LABELS["back"]["sr"], callback_data=f"calv:{token}:back"),
                InlineKeyboardButton(BUTTON_LABELS["close"]["sr"], callback_data=f"calv:{token}:close"),
            ]
        ]
        await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))
        return

    from src.bot.child.ui_labels import BUTTON_LABELS

    lines = [f"📅 {d.strftime('%d.%m.%Y')}", ""]
    rows = []
    for a in apts:
        t = f"{a.start_time.strftime('%H:%M')}–{a.end_time.strftime('%H:%M')}"
        emp = emp_names.get(a.employee_id, "—") if a.employee_id is not None else "—"
        lines.append(f"• {t} — {a.client_name} — {emp}")
        rows.append(
            [
                InlineKeyboardButton(
                    f"✏️ Izmeni {t} {a.client_name}", callback_data=f"edit_sel:{a.id}"
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(BUTTON_LABELS["back"]["sr"], callback_data=f"calv:{token}:back"),
            InlineKeyboardButton(BUTTON_LABELS["close"]["sr"], callback_data=f"calv:{token}:close"),
        ]
    )
    await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows))


async def handle_appointment_calendar_open(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()
    await start_appointment_calendar(update, context)
