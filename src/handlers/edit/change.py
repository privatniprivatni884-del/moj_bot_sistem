from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.ext import ContextTypes

from src.handlers.edit.shared import _show_what_menu
from src.models.child import Appointment, Employee

logger = logging.getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


def _get_working_hours(cfg):
    def _parse_time(t: str) -> time:
        parts = t.split(":")
        return time(int(parts[0]), int(parts[1]))

    from src.services.scheduler import WorkingHours

    wh = []
    for sch in cfg.bot.schedule:
        wh.append(
            WorkingHours(sch.day_of_week, _parse_time(sch.start_time), _parse_time(sch.end_time))
        )
    return wh


async def edit_change_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    parts = query.data.split(":")
    if len(parts) < 2:
        return
    action = parts[0]
    appt_id = int(parts[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        return

    from src.handlers.edit import load_config

    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            return

        if action == "edit_date":
            today = date.today()
            buttons = []
            row = []
            for i in range(14):
                d = today + timedelta(days=i)
                row.append(
                    InlineKeyboardButton(
                        d.strftime("%d.%m"),
                        callback_data=f"edit_date_pick:{appt_id}:{d.isoformat()}",
                    )
                )
                if len(row) == 4:
                    buttons.append(row)
                    row = []
            if row:
                buttons.append(row)
            buttons.append(
                [InlineKeyboardButton(_label("back"), callback_data=f"edit_what:{appt_id}")]
            )
            buttons.append(
                [InlineKeyboardButton(_label("cancel_action"), callback_data=f"edit_cancel:{appt_id}")]
            )
            if isinstance(query.message, Message):
                await query.edit_message_text(
                    f"Izaberite novi datum:\nTrenutno: {apt.appointment_date.strftime('%d.%m.%Y')}",
                    reply_markup=InlineKeyboardMarkup(buttons),
                )

        elif action == "edit_svc":
            current_svc_id = apt.service_id
            from src.handlers.booking import _get_active_services

            services = await _get_active_services(sm, cfg)
            buttons = []
            for s in services:
                marker = "\u2705 " if s.id == current_svc_id else ""
                buttons.append(
                    [
                        InlineKeyboardButton(
                            f"{marker}{s.name} \u2014 {s.duration_minutes}min",
                            callback_data=f"edit_svc_pick:{appt_id}:{s.id}",
                        )
                    ]
                )
            buttons.append(
                [InlineKeyboardButton(_label("back"), callback_data=f"edit_what:{appt_id}")]
            )
            buttons.append(
                [InlineKeyboardButton(_label("cancel_action"), callback_data=f"edit_cancel:{appt_id}")]
            )
            if isinstance(query.message, Message):
                await query.edit_message_text(
                    "Izaberite novu uslugu:",
                    reply_markup=InlineKeyboardMarkup(buttons),
                )

        elif action == "edit_emp":
            employees = await session.execute(
                select(Employee).where(Employee.owner_id == apt.owner_id, Employee.is_active)
            )
            emp_list = list(employees.scalars().all())
            buttons = []
            for e in emp_list:
                buttons.append(
                    [InlineKeyboardButton(e.name, callback_data=f"edit_emp_pick:{appt_id}:{e.id}")]
                )
            buttons.append(
                [InlineKeyboardButton(_label("back"), callback_data=f"edit_what:{appt_id}")]
            )
            buttons.append(
                [InlineKeyboardButton(_label("cancel_action"), callback_data=f"edit_cancel:{appt_id}")]
            )
            if isinstance(query.message, Message):
                await query.edit_message_text(
                    "Izaberite novog zaposlenog:",
                    reply_markup=InlineKeyboardMarkup(buttons),
                )


async def edit_pick_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not query.data:
        return
    parts = query.data.split(":")
    if len(parts) < 2:
        return
    action = parts[0]
    appt_id = int(parts[1])

    if not context.user_data:
        return

    if action == "edit_svc_pick":
        svc_id = int(parts[2])
        context.user_data["edit_new_service_id"] = svc_id
        context.user_data.setdefault("edit_changes", {})["service"] = True
        from src.handlers.booking import _get_active_services
        from src.handlers.edit import load_config

        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        sm = context.bot_data.get("_sessionmaker")
        services = await _get_active_services(sm, cfg)
        for s in services:
            if s.id == svc_id:
                if isinstance(query.message, Message):
                    await query.edit_message_text(f"Usluga promenjena na: {s.name}")
                break
        else:
            if isinstance(query.message, Message):
                await query.edit_message_text("Usluga promenjena.")
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)

    elif action == "edit_date_pick":
        new_date = date.fromisoformat(parts[2])
        context.user_data["edit_new_date"] = new_date
        from src.handlers.edit import load_config

        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        from src.handlers.booking import _get_existing_slots

        existing = await _get_existing_slots(cfg, new_date, context, exclude_appointment_id=appt_id)
        date_pick_svc_id: int | None = context.user_data.get("edit_new_service_id")
        if not date_pick_svc_id:
            sm = context.bot_data.get("_sessionmaker")
            if sm:
                async with sm() as session:
                    result = await session.execute(
                        select(Appointment).where(Appointment.id == appt_id)
                    )
                    apt = result.scalar_one_or_none()
                    if apt:
                        date_pick_svc_id = apt.service_id
        svc_duration: int = 30
        if date_pick_svc_id:
            from src.handlers.booking import _get_active_services
            from src.handlers.edit import load_config

            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            services = await _get_active_services(
                context.bot_data.get("_sessionmaker"), cfg
            )
            for s in services:
                if s.id == date_pick_svc_id:
                    svc_duration = s.duration_minutes
                    break
        from src.handlers.edit import _get_working_hours
        from src.services.scheduler import ServiceConfig, generate_slots

        wh = _get_working_hours(cfg)
        svc_cfg = ServiceConfig("", svc_duration, 0, 0)  # type: ignore[arg-type]
        from src.handlers.booking import _get_overrides

        overrides = await _get_overrides(context, new_date)
        emp_id = context.user_data.get("edit_new_employee_id")
        from src.services.scheduler import Slot
        from typing import cast
        slots = cast(list[Slot], generate_slots(
            new_date, svc_cfg, wh, existing, overrides=overrides, employee_hours=None
        ))
        if not slots:
            from src.services.help import help_suffix

            if isinstance(query.message, Message):
                await query.edit_message_text(
                    help_suffix(
                        context,
                        "Nema slobodnih termina za izabrani datum.",
                        "Probajte drugi datum.",
                    )
                )
            return
        buttons = []
        row = []
        for s in slots:  # type: ignore[assignment,attr-defined]
            row.append(
                InlineKeyboardButton(
                    s.start.strftime("%H:%M"),  # type: ignore[attr-defined]
                    callback_data=f"edit_slot_pick:{appt_id}:{s.start.isoformat()}",  # type: ignore[attr-defined]
                )
            )
            if len(row) == 4:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append(
            [InlineKeyboardButton(_label("back"), callback_data=f"edit_date:{appt_id}")]
        )
        buttons.append(
            [InlineKeyboardButton(_label("cancel_action"), callback_data=f"edit_cancel:{appt_id}")]
        )
        if isinstance(query.message, Message):
            await query.edit_message_text(
                f"Dostupni termini za {new_date.strftime('%d.%m.%Y')}:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )

    elif action == "edit_slot_pick":
        if len(parts) < 3:
            return
        new_time = time.fromisoformat(":".join(parts[2:]))
        if context.user_data:
            context.user_data["edit_new_start_time"] = new_time
        slot_pick_svc_id: int | None = context.user_data.get("edit_new_service_id") if context.user_data else None
        duration = 30
        if slot_pick_svc_id is not None:
            from src.handlers.booking import _get_active_services
            from src.handlers.edit import load_config

            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            services = await _get_active_services(
                context.bot_data.get("_sessionmaker"), cfg
            )
            for s in services:
                if s.id == slot_pick_svc_id:
                    duration = s.duration_minutes
                    break
        start_dt = datetime.combine(date.today(), new_time)
        end_dt = start_dt + timedelta(minutes=duration)
        if context.user_data:
            context.user_data["edit_new_end_time"] = end_dt.time()
            context.user_data.setdefault("edit_changes", {})["date"] = True
        if isinstance(query.message, Message):
            await query.edit_message_text(
                f"Novo vreme: {new_time.strftime('%H:%M')} - {end_dt.time().strftime('%H:%M')}"
            )
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)

    elif action == "edit_emp_pick":
        emp_id = int(parts[2])
        if context.user_data:
            context.user_data["edit_new_employee_id"] = emp_id
            context.user_data.setdefault("edit_changes", {})["employee"] = True
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Employee).where(Employee.id == emp_id))
                emp = result.scalar_one_or_none()
                if emp and isinstance(query.message, Message):
                    await query.edit_message_text(f"Zaposleni promenjen na: {emp.name}")
        elif isinstance(query.message, Message):
            await query.edit_message_text("Zaposleni promenjen.")
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)
