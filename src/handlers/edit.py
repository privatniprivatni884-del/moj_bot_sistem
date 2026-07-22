from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from src.config import load_config
from src.models.child import Appointment, Employee, EmployeeService, Service

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)

BOT_DATA_PROPOSALS_KEY = "_edit_proposals"


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    return cfg.bot.owner_id


async def edit_select_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    owner_id = _get_owner_id(context)
    if not owner_id or update.effective_user.id != owner_id:
        await query.edit_message_text("Nemate dozvolu za ovu akciju.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()

    if not apt or apt.status != "confirmed":
        await query.edit_message_text("Termin nije dostupan za izmenu.")
        return
    if apt.appointment_date < date.today():
        await query.edit_message_text("Ne možete menjadi prošle termine.")
        return

    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    if appt_id in proposals:
        await query.edit_message_text("Već postoji aktivni predlog izmene za ovaj termin. Sačekajte odgovor klijenta.")
        return

    context.user_data["edit_appointment_id"] = appt_id
    context.user_data["edit_changes"] = {}
    context.user_data["edit_new_date"] = None
    context.user_data["edit_new_start_time"] = None
    context.user_data["edit_new_end_time"] = None
    context.user_data["edit_new_service_id"] = None
    context.user_data["edit_new_employee_id"] = None
    context.user_data["edit_reason"] = None

    await _show_what_menu(query, context, apt)


async def edit_what_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        return
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
    if not apt:
        return
    await _show_what_menu(query, context, apt)


async def _show_what_menu(query, context, apt) -> None:
    changes = context.user_data.get("edit_changes", {})
    date_label = "\u2705 " if changes.get("date") else ""
    svc_label = "\u2705 " if changes.get("service") else ""
    emp_label = "\u2705 " if changes.get("employee") else ""
    lines = [
        "Izmena termina",
        "",
        "\u0160ta \u017eelite da izmenite?",
        "",
        f"Trenutno: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
    ]
    kb = [
        [InlineKeyboardButton(f"{date_label}\U0001f4c5 Datum/Vreme", callback_data=f"edit_date:{apt.id}")],
        [InlineKeyboardButton(f"{svc_label}\U0001f6e0 Usluga", callback_data=f"edit_svc:{apt.id}")],
        [InlineKeyboardButton(f"{emp_label}\U0001f464 Zaposleni", callback_data=f"edit_emp:{apt.id}")],
        [InlineKeyboardButton("\u2705 Gotovo", callback_data=f"edit_done:{apt.id}")],
        [InlineKeyboardButton("\u274c Odustani", callback_data=f"edit_cancel:{apt.id}")],
    ]
    await query.edit_message_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))


async def edit_change_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    action = parts[0]
    appt_id = int(parts[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        return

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
                row.append(InlineKeyboardButton(d.strftime("%d.%m"), callback_data=f"edit_date_pick:{appt_id}:{d.isoformat()}"))
                if len(row) == 4:
                    buttons.append(row)
                    row = []
            if row:
                buttons.append(row)
            buttons.append([InlineKeyboardButton("\U0001f519 Nazad", callback_data=f"edit_what:{appt_id}")])
            await query.edit_message_text(
                f"Izaberite novi datum:\nTrenutno: {apt.appointment_date.strftime('%d.%m.%Y')}",
                reply_markup=InlineKeyboardMarkup(buttons),
            )

        elif action == "edit_svc":
            current_svc_id = apt.service_id
            buttons = []
            for s in cfg.bot.services:
                marker = "\u2705 " if s.id == current_svc_id else ""
                buttons.append([InlineKeyboardButton(f"{marker}{s.name} \u2014 {s.duration_minutes}min", callback_data=f"edit_svc_pick:{appt_id}:{s.id}")])
            buttons.append([InlineKeyboardButton("\U0001f519 Nazad", callback_data=f"edit_what:{appt_id}")])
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
                buttons.append([InlineKeyboardButton(e.name, callback_data=f"edit_emp_pick:{appt_id}:{e.id}")])
            buttons.append([InlineKeyboardButton("\U0001f519 Nazad", callback_data=f"edit_what:{appt_id}")])
            await query.edit_message_text(
                "Izaberite novog zaposlenog:",
                reply_markup=InlineKeyboardMarkup(buttons),
            )


async def edit_pick_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    parts = query.data.split(":")
    action = parts[0]
    appt_id = int(parts[1])

    if action == "edit_svc_pick":
        svc_id = int(parts[2])
        context.user_data["edit_new_service_id"] = svc_id
        context.user_data["edit_changes"]["service"] = True
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        for s in cfg.bot.services:
            if s.id == svc_id:
                await query.edit_message_text(f"Usluga promenjena na: {s.name}")
                break
        else:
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
        cfg = load_config(context.bot_data.get("_bot_id", "config"))
        from src.handlers.booking import _get_existing_slots
        existing = await _get_existing_slots(cfg, new_date, context, exclude_appointment_id=appt_id)
        svc_id = context.user_data.get("edit_new_service_id")
        if not svc_id:
            sm = context.bot_data.get("_sessionmaker")
            if sm:
                async with sm() as session:
                    result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                    apt = result.scalar_one_or_none()
                    if apt:
                        svc_id = apt.service_id
        svc_duration = 30
        if svc_id:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            for s in cfg.bot.services:
                if s.id == svc_id:
                    svc_duration = s.duration_minutes
                    break
        from src.services.scheduler import ServiceConfig, generate_slots
        wh = _get_working_hours(cfg)
        svc_cfg = ServiceConfig("", svc_duration, 0, 0)
        from src.handlers.booking import _get_overrides
        overrides = await _get_overrides(context, new_date)
        emp_id = context.user_data.get("edit_new_employee_id")
        slots = generate_slots(new_date, svc_cfg, wh, existing, overrides=overrides, employee_hours=None)
        if not slots:
            await query.edit_message_text("Nema slobodnih termina za izabrani datum.")
            return
        buttons = []
        row = []
        for s in slots:
            row.append(InlineKeyboardButton(s.start.strftime("%H:%M"), callback_data=f"edit_slot_pick:{appt_id}:{s.start.isoformat()}"))
            if len(row) == 4:
                buttons.append(row)
                row = []
        if row:
            buttons.append(row)
        buttons.append([InlineKeyboardButton("\U0001f519 Nazad", callback_data=f"edit_date:{appt_id}")])
        await query.edit_message_text(
            f"Dostupni termini za {new_date.strftime('%d.%m.%Y')}:",
            reply_markup=InlineKeyboardMarkup(buttons),
        )

    elif action == "edit_slot_pick":
        new_time = time.fromisoformat(":".join(parts[2:]))
        context.user_data["edit_new_start_time"] = new_time
        svc_id = context.user_data.get("edit_new_service_id")
        duration = 30
        if svc_id:
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            for s in cfg.bot.services:
                if s.id == svc_id:
                    duration = s.duration_minutes
                    break
        start_dt = datetime.combine(date.today(), new_time)
        end_dt = start_dt + timedelta(minutes=duration)
        context.user_data["edit_new_end_time"] = end_dt.time()
        context.user_data["edit_changes"]["date"] = True
        await query.edit_message_text(f"Novo vreme: {new_time.strftime('%H:%M')} - {end_dt.time().strftime('%H:%M')}")
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)

    elif action == "edit_emp_pick":
        emp_id = int(parts[2])
        context.user_data["edit_new_employee_id"] = emp_id
        context.user_data["edit_changes"]["employee"] = True
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Employee).where(Employee.id == emp_id))
                emp = result.scalar_one_or_none()
                if emp:
                    await query.edit_message_text(f"Zaposleni promenjen na: {emp.name}")
        else:
            await query.edit_message_text("Zaposleni promenjen.")
        sm = context.bot_data.get("_sessionmaker")
        if sm:
            async with sm() as session:
                result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
                apt = result.scalar_one_or_none()
                if apt:
                    await _show_what_menu(query, context, apt)


def _get_working_hours(cfg):
    def _parse_time(t: str) -> time:
        parts = t.split(":")
        return time(int(parts[0]), int(parts[1]))
    from src.services.scheduler import WorkingHours
    wh = []
    for sch in cfg.bot.schedule:
        wh.append(WorkingHours(sch.day_of_week, _parse_time(sch.start_time), _parse_time(sch.end_time)))
    return wh


async def edit_done_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    changes = context.user_data.get("edit_changes", {})
    if not changes:
        await query.edit_message_text("Niste uneli nijednu izmenu.")
        return
    await query.edit_message_text(
        "Unesite razlog izmene (obavezno):",
    )
    context.user_data["edit_awaiting_reason"] = True


async def edit_reason_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data.get("edit_awaiting_reason"):
        return
    reason = update.message.text.strip()
    if not reason:
        await update.message.reply_text("Razlog ne mo\u017ee biti prazan. Molimo unesite razlog izmene:")
        return
    context.user_data["edit_reason"] = reason
    context.user_data["edit_awaiting_reason"] = False
    appt_id = context.user_data["edit_appointment_id"]
    changes = context.user_data["edit_changes"]

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Gre\u0161ka: baza podataka nije dostupna.")
        return
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            await update.message.reply_text("Termin nije prona\u0111en.")
            return
        svc_result = await session.execute(select(Service).where(Service.id == apt.service_id))
        current_svc = svc_result.scalar_one_or_none()
        new_svc_name = ""
        if changes.get("service") and context.user_data.get("edit_new_service_id"):
            new_svc_result = await session.execute(
                select(Service).where(Service.id == context.user_data["edit_new_service_id"])
            )
            new_svc = new_svc_result.scalar_one_or_none()
            new_svc_name = new_svc.name if new_svc else ""

        lines = [
            "\U0001f4cb Pregled izmene:",
            "",
            f"\U0001f7e2 Staro: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
        ]
        if current_svc:
            lines.append(f"   Usluga: {current_svc.name}")
        if changes.get("date"):
            new_d = context.user_data["edit_new_date"] or apt.appointment_date
            new_st = context.user_data["edit_new_start_time"] or apt.start_time
            new_et = context.user_data["edit_new_end_time"] or apt.end_time
            lines.append(f"\U0001f195 Novo vreme: {new_d.strftime('%d.%m.%Y')} {new_st.strftime('%H:%M')} - {new_et.strftime('%H:%M')}")
        if changes.get("service") and new_svc_name:
            lines.append(f"\U0001f195 Usluga: {new_svc_name}")
        if changes.get("employee"):
            emp_result = await session.execute(
                select(Employee).where(Employee.id == context.user_data["edit_new_employee_id"])
            )
            new_emp = emp_result.scalar_one_or_none()
            if new_emp:
                lines.append(f"\U0001f195 Zaposleni: {new_emp.name}")
        lines.append(f"\nRazlog: {reason}")
        lines.append("\nPo\u0161alji predlog klijentu?")

    kb = [
        [InlineKeyboardButton("\u2705 Po\u0161alji predlog", callback_data=f"edit_submit:{appt_id}")],
        [InlineKeyboardButton("\u274c Odustani", callback_data=f"edit_cancel:{appt_id}")],
    ]
    await update.message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(kb))


async def edit_submit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Gre\u0161ka: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt:
            await query.edit_message_text("Termin nije prona\u0111en.")
            return

        proposal = {
            "appointment_id": appt_id,
            "owner_id": apt.owner_id,
            "owner_telegram_id": load_config(context.bot_data.get("_bot_id", "config")).bot.owner_id,
            "client_telegram_id": apt.client_telegram_id,
            "changes": dict(context.user_data.get("edit_changes", {})),
            "new_date": context.user_data.get("edit_new_date"),
            "new_start_time": context.user_data.get("edit_new_start_time"),
            "new_end_time": context.user_data.get("edit_new_end_time"),
            "new_service_id": context.user_data.get("edit_new_service_id"),
            "new_employee_id": context.user_data.get("edit_new_employee_id"),
            "reason": context.user_data.get("edit_reason", ""),
            "old_service_id": apt.service_id,
            "old_employee_id": apt.employee_id,
            "old_date": apt.appointment_date,
            "old_start_time": apt.start_time,
            "old_end_time": apt.end_time,
        }

        proposals = context.bot_data.setdefault(BOT_DATA_PROPOSALS_KEY, {})
        proposals[appt_id] = proposal

        old_lines = [
            "\U0001f4dd Predlog izmene termina",
            "Salon predla\u017ee promenu va\u0161eg termina:",
            "",
            f"\U0001f7e2 Staro: {apt.appointment_date.strftime('%d.%m.%Y')} {apt.start_time.strftime('%H:%M')}",
        ]
        new_lines = []
        if proposal["changes"].get("date"):
            nd = proposal["new_date"] or apt.appointment_date
            ns = proposal["new_start_time"] or apt.start_time
            ne = proposal["new_end_time"] or apt.end_time
            new_lines.append(f"   Vreme: {nd.strftime('%d.%m.%Y')} {ns.strftime('%H:%M')} - {ne.strftime('%H:%M')}")
        if proposal["changes"].get("service") and proposal["new_service_id"]:
            svc_result = await session.execute(
                select(Service).where(Service.id == proposal["new_service_id"])
            )
            svc = svc_result.scalar_one_or_none()
            if svc:
                new_lines.append(f"   Usluga: {svc.name}")
        if proposal["changes"].get("employee") and proposal["new_employee_id"]:
            emp_result = await session.execute(
                select(Employee).where(Employee.id == proposal["new_employee_id"])
            )
            emp = emp_result.scalar_one_or_none()
            if emp:
                new_lines.append(f"   Zaposleni: {emp.name}")
        new_lines.append(f"\nRazlog: {proposal['reason']}")
        client_text = "\n".join(old_lines + ["\U0001f195 Novo:"] + new_lines + [
            "",
            "[\u2705 Prihvati] ili [\u274c Otka\u017ei termin]"
        ])

        kb = [
            [InlineKeyboardButton("\u2705 Prihvati", callback_data=f"client_edit_accept:{appt_id}")],
            [InlineKeyboardButton("\u274c Otka\u017ei termin", callback_data=f"client_edit_reject:{appt_id}")],
        ]

        try:
            await context.bot.send_message(
                chat_id=apt.client_telegram_id,
                text=client_text,
                reply_markup=InlineKeyboardMarkup(kb),
            )
            await query.edit_message_text("\u2705 Predlog izmene poslat klijentu.")
            _clear_edit_state(context.user_data)
        except Exception:
            logger.exception("Failed to send edit notification to client")
            proposals.pop(appt_id, None)
            await query.edit_message_text(
                "Gre\u0161ka: nije mogu\u0107e poslati obave\u0161tenje klijentu. Izmena poni\u0161tena."
            )


async def edit_cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    _clear_edit_state(context.user_data)
    await query.edit_message_text("Izmena termina otkazana.")


def _clear_edit_state(user_data: dict) -> None:
    for key in list(user_data):
        if key.startswith("edit_"):
            del user_data[key]


async def client_accept_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if not apt or apt.status != "confirmed":
            await query.edit_message_text("Termin više nije dostupan.")
            proposals.pop(appt_id, None)
            return

        # Check if appointment time has passed
        if apt.appointment_date < date.today():
            await query.edit_message_text("Nažalost, termin je već prošao.")
            proposals.pop(appt_id, None)
            return

        # Verify service↔employee consistency if both changed
        if proposal["changes"].get("service") and proposal["changes"].get("employee"):
            new_svc_id = proposal["new_service_id"]
            new_emp_id = proposal["new_employee_id"]
            emp_svc_result = await session.execute(
                select(EmployeeService).where(
                    EmployeeService.employee_id == new_emp_id,
                    EmployeeService.service_id == new_svc_id,
                )
            )
            # If EmployeeService records exist and this pair is not found, it's invalid
            all_emp_svc = await session.execute(
                select(EmployeeService).where(EmployeeService.employee_id == new_emp_id)
            )
            if all_emp_svc.scalars().all() and not emp_svc_result.scalar_one_or_none():
                await query.edit_message_text(
                    "Izabrani zaposleni ne pruža izabranu uslugu. "
                    "Molimo kontaktirajte salon za dogovor."
                )
                proposals.pop(appt_id, None)
                return

        # Re-check availability
        if proposal["changes"].get("date"):
            new_date = proposal["new_date"] or apt.appointment_date
            from src.handlers.booking import _get_existing_slots
            cfg = load_config(context.bot_data.get("_bot_id", "config"))
            existing = await _get_existing_slots(cfg, new_date, context, exclude_appointment_id=appt_id)
            new_start = proposal["new_start_time"] or apt.start_time
            new_end = proposal["new_end_time"] or apt.end_time
            for slot in existing:
                if slot.start == new_start and slot.end == new_end:
                    await query.edit_message_text(
                        "Nažalost, termin je već zauzet. "
                        "Molimo vas da kontaktirate salon za dogovor oko novog termina."
                    )
                    proposals.pop(appt_id, None)
                    return

        # Apply changes
        if proposal["changes"].get("date"):
            apt.appointment_date = proposal["new_date"] or apt.appointment_date
            apt.start_time = proposal["new_start_time"] or apt.start_time
            apt.end_time = proposal["new_end_time"] or apt.end_time
            apt.reminder_sent_24h = False
            apt.reminder_sent_2h = False
        if proposal["changes"].get("service") and proposal["new_service_id"]:
            apt.service_id = proposal["new_service_id"]
        if proposal["changes"].get("employee") and proposal["new_employee_id"]:
            apt.employee_id = proposal["new_employee_id"]

        await session.commit()

        await query.edit_message_text(
            "✅ Izmena termina prihvaćena. Vaš termin je ažuriran."
        )

        # Notify owner
        try:
            await context.bot.send_message(
                chat_id=proposal["owner_telegram_id"],
                text=f"✅ Klijent je prihvatio izmenu termina #{appt_id}.",
            )
        except Exception:
            logger.exception("Failed to notify owner about accepted edit")

    proposals.pop(appt_id, None)


async def client_reject_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    appt_id = int(query.data.split(":")[1])
    proposals = context.bot_data.get(BOT_DATA_PROPOSALS_KEY, {})
    proposal = proposals.get(appt_id)
    if not proposal:
        await query.edit_message_text("Ovaj predlog izmene više nije važeći.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greška: baza podataka nije dostupna.")
        return

    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == appt_id))
        apt = result.scalar_one_or_none()
        if apt and apt.status == "confirmed":
            apt.status = "cancelled"
            await session.commit()

        await query.edit_message_text(
            "❌ Vaš termin je otkazan po vašem zahtevu."
        )

        try:
            await context.bot.send_message(
                chat_id=proposal["owner_telegram_id"],
                text=f"❌ Klijent je otkazao termin #{appt_id} nakon predloga izmene.",
            )
        except Exception:
            logger.exception("Failed to notify owner about rejected edit")

    proposals.pop(appt_id, None)


edit_select_callback = CallbackQueryHandler(edit_select_handler, pattern=r"^edit_sel:\d+$")
edit_what_callback = CallbackQueryHandler(edit_what_handler, pattern=r"^edit_what:\d+$")
edit_change_callback = CallbackQueryHandler(
    edit_change_handler, pattern=r"^edit_(date|svc|emp):\d+$"
)
edit_pick_callback = CallbackQueryHandler(
    edit_pick_handler,
    pattern=r"^edit_(svc_pick|date_pick|slot_pick|emp_pick):\d+.*$",
)
edit_done_callback = CallbackQueryHandler(edit_done_handler, pattern=r"^edit_done:\d+$")
edit_submit_callback = CallbackQueryHandler(edit_submit_handler, pattern=r"^edit_submit:\d+$")
edit_cancel_callback = CallbackQueryHandler(edit_cancel_handler, pattern=r"^edit_cancel:\d+$")
edit_reason_text = MessageHandler(filters.TEXT & ~filters.COMMAND, edit_reason_text_handler)
client_accept_callback = CallbackQueryHandler(
    client_accept_handler, pattern=r"^client_edit_accept:\d+$"
)
client_reject_callback = CallbackQueryHandler(
    client_reject_handler, pattern=r"^client_edit_reject:\d+$"
)
