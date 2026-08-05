from __future__ import annotations

import csv
import io
import json
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, filters

from src.config import load_config  # noqa: F401
from src.handlers.bulk_import.core import (
    _do_import,
    _format_errors,
    _get_owner_db_id,
    _get_owner_id,
)
from src.handlers.bulk_import.templates import _send_template_csv, _send_template_json
from src.models.child import Employee, EmployeeSchedule, EmployeeService, ImportLog, Service
from src.services.importer import (
    export_promotions,
    export_services,
    import_rows_async,  # noqa: F401
    normalize_employee_rows,
    parse_csv,
    parse_json,
    undo_import_async,
    validate_rows,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: F401

logger = __import__("logging").getLogger(__name__)


async def cmd_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    keyboard = [
        [InlineKeyboardButton("👥 Zaposleni i raspored", callback_data="import_type_employees")],
        [InlineKeyboardButton("🎯 Promocije", callback_data="import_type_promotions")],
        [InlineKeyboardButton("💼 Usluge", callback_data="import_type_services")],
        [InlineKeyboardButton("📖 Uputstvo", callback_data="import_help")],
    ]
    await update.message.reply_text(
        "📥 Import podataka\n\n"
        "Izaberi sta zelis da uvezes. Dobicis template koji popunis i posaljes nazad.",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def handle_import_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    if query.data.startswith("import_type_"):
        etype = query.data[len("import_type_") :]
        context.user_data["_import_type"] = etype
        await _send_template_csv(query.message, context, import_type=etype)
        return

    if query.data == "import_template_csv":
        await _send_template_csv(query.message, context)
    elif query.data == "import_template_json":
        await _send_template_json(query.message, context)
    elif query.data == "import_help":
        await query.edit_message_text(
            "Kako da napravim fajl?\n\n"
            "1. Otvorite template u Excel-u ili editoru\n"
            "2. Popunite podatke (jedan red po danu po zaposlenom)\n"
            "3. Sacuvajte kao CSV ili JSON\n"
            "4. Posaljite fajl nazad botu\n\n"
            "Bitno: UTF-8 encoding, zarez kao delimiter za CSV."
        )
    elif query.data == "import_confirm":
        await _do_import(query, context, mode="merge", strict=True)
    elif query.data == "import_confirm_lenient":
        await _do_import(query, context, mode="merge", strict=False)
    elif query.data == "import_confirm_replace":
        await _do_import(query, context, mode="replace", strict=True)
    elif query.data == "import_cancel":
        context.user_data.pop("import_data", None)
        await query.edit_message_text("Import otkazan.")


async def handle_import_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        return

    doc = update.message.document
    if not doc:
        await update.message.reply_text("Posalji dokument (CSV ili JSON fajl).")
        return

    file_name = doc.file_name or ""
    is_csv = file_name.lower().endswith(".csv")
    is_json = file_name.lower().endswith(".json")

    if not is_csv and not is_json:
        await update.message.reply_text(
            "Podrzani formati: CSV (.csv) i JSON (.json).\n"
            "Posalji fajl sa odgovarajucom formatom ili klikni /template_csv /template_json."
        )
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    try:
        file = await doc.get_file()
        content_bytes = await file.download_as_bytearray()
        content = content_bytes.decode("utf-8")
    except Exception as e:
        logger.error("Failed to download import file: %s", e)
        await update.message.reply_text("Greska pri preuzimanju fajla. Pokusaj ponovo.")
        return

    etype = context.user_data.get("_import_type", "employees")

    try:
        if is_csv:
            raw = parse_csv(content)
            rows = normalize_employee_rows(raw) if etype == "employees" else raw
        else:
            rows = parse_json(content)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    if not rows:
        await update.message.reply_text("Fajl je prazan ili nema validnih redova.")
        return

    if etype == "promotions":
        from src.services.importer import validate_promotion_rows

        async with sm() as session:
            known = (
                await session.execute(
                    select(Service).where(Service.owner_id == owner_id, Service.is_active)
                )
            ).scalars().all()
        valid, errors = validate_promotion_rows(rows, known)
        if errors:
            err_text = _format_errors(errors)
            await update.message.reply_text(
                f"Pronadjeno {len(errors)} greske/a.\n\n{err_text}\n\n"
                f"Popravi greske i posalji fajl ponovo."
            )
            return
        context.user_data["import_data"] = {
            "rows": valid,
            "owner_id": owner_id,
            "filename": file_name,
            "format": "csv" if is_csv else "json",
        }
        keyboard = [
            [InlineKeyboardButton("Dodaj", callback_data="import_confirm")],
            [InlineKeyboardButton("Otkazi", callback_data="import_cancel")],
        ]
        await update.message.reply_text(
            f"Validacija prosla!\n\nPromocija: {len(valid)}\n\nDodaj promocije?",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    if etype == "services":
        from src.services.importer import validate_service_rows

        async with sm() as session:
            existing = (
                await session.execute(
                    select(Service).where(Service.owner_id == owner_id, Service.is_active)
                )
            ).scalars().all()
        valid, errors = validate_service_rows(rows, existing)
        if errors:
            err_text = _format_errors(errors)
            await update.message.reply_text(
                f"Pronadjeno {len(errors)} greske/a.\n\n{err_text}\n\n"
                f"Popravi greske i posalji fajl ponovo."
            )
            return
        context.user_data["import_data"] = {
            "rows": valid,
            "owner_id": owner_id,
            "filename": file_name,
            "format": "csv" if is_csv else "json",
        }
        keyboard = [
            [InlineKeyboardButton("Dodaj", callback_data="import_confirm")],
            [InlineKeyboardButton("Otkazi", callback_data="import_cancel")],
        ]
        await update.message.reply_text(
            f"Validacija prosla!\n\nUsluga: {len(valid)}\n\nDodaj usluge?",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    valid, errors = await validate_rows(rows, owner_id, sm)

    if errors:
        err_text = _format_errors(errors)
        await update.message.reply_text(
            f"Pronadjeno {len(errors)} greske/a.\n\n{err_text}\n\n"
            f"Popravi greske i posalji fajl ponovo."
        )
        return

    emp_names = sorted(set(r["name"] for r in valid))
    total_days = sum(1 for r in valid if r.get("day") is not None)
    total_svc = sum(len(r.get("services", [])) for r in valid)

    context.user_data["import_data"] = {
        "rows": valid,
        "owner_id": owner_id,
        "filename": file_name,
        "format": "csv" if is_csv else "json",
    }

    keyboard = [
        [InlineKeyboardButton("Merge (dodaj)", callback_data="import_confirm")],
        [InlineKeyboardButton("Replace (zameni)", callback_data="import_confirm_replace")],
        [InlineKeyboardButton("Merge + Lenient", callback_data="import_confirm_lenient")],
        [InlineKeyboardButton("Otkazi", callback_data="import_cancel")],
    ]
    await update.message.reply_text(
        f"Validacija prosla!\n\n"
        f"Zaposlenih: {len(emp_names)}\n"
        f"Radnih dana: {total_days}\n"
        f"Veza sa uslugama: {total_svc}\n\n"
        f"Odaberi nacin importa:",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def cmd_template_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return
    import_type = context.user_data.get("_import_type", "employees")
    await _send_template_csv(update.message, context, import_type=import_type)


async def cmd_template_json(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return
    await _send_template_json(update.message, context)


async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    fmt = "csv"
    etype = "employees"
    if context.args:
        if context.args[0].lower() in ("json", "csv"):
            fmt = context.args[0].lower()
        else:
            etype = context.args[0].lower()
        if len(context.args) > 1 and context.args[1].lower() in ("json", "csv"):
            fmt = context.args[1].lower()

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    if etype == "promotions":
        async with sm() as session:
            content = await export_promotions(session, owner_id)
        if not content:
            await update.message.reply_text("Nema promocija za export.")
            return
        await update.message.reply_document(
            document=io.BytesIO(content.encode("utf-8")),
            filename="export_promotions.csv",
            caption="Eksportovanih promocija",
        )
        return

    if etype == "services":
        async with sm() as session:
            content = await export_services(session, owner_id)
        if not content:
            await update.message.reply_text("Nema usluga za export.")
            return
        await update.message.reply_document(
            document=io.BytesIO(content.encode("utf-8")),
            filename="export_services.csv",
            caption="Eksportovanih usluga",
        )
        return

    async with sm() as session:
        employees = await session.execute(
            select(Employee).where(Employee.owner_id == owner_id, Employee.is_active)
        )
        emps = employees.scalars().all()

        if not emps:
            await update.message.reply_text("Nema zaposlenih za export.")
            return

        emp_ids = [e.id for e in emps]

        sched_result = await session.execute(
            select(EmployeeSchedule).where(EmployeeSchedule.employee_id.in_(emp_ids))
        )
        all_schedules = sched_result.scalars().all()

        svc_result = await session.execute(
            select(EmployeeService.employee_id, Service.name)
            .join(Service, EmployeeService.service_id == Service.id)
            .where(EmployeeService.employee_id.in_(emp_ids))
        )
        svc_rows = svc_result.all()

        sched_by_emp: dict[int, list] = {}
        for s in all_schedules:
            sched_by_emp.setdefault(s.employee_id, []).append(s)

        svc_by_emp: dict[int, list[str]] = {}
        for emp_id, svc_name in svc_rows:
            svc_by_emp.setdefault(emp_id, []).append(svc_name)

        all_rows = []
        for emp in emps:
            schedules = sched_by_emp.get(emp.id, [])
            svc_names = svc_by_emp.get(emp.id, [])

            if not schedules:
                all_rows.append(
                    {
                        "name": emp.name,
                        "telegram_id": emp.telegram_id,
                        "phone": emp.phone,
                        "day": "",
                        "start_time": "",
                        "end_time": "",
                        "services": svc_names,
                    }
                )
            else:
                for s in schedules:
                    all_rows.append(
                        {
                            "name": emp.name,
                            "telegram_id": emp.telegram_id,
                            "phone": emp.phone,
                            "day": s.day_of_week,
                            "start_time": s.start_time.strftime("%H:%M"),
                            "end_time": s.end_time.strftime("%H:%M"),
                            "services": svc_names,
                        }
                    )

    if fmt == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"]
        )
        for r in all_rows:
            tg = str(r["telegram_id"]) if r["telegram_id"] else ""
            svc = ",".join(r["services"])
            writer.writerow(
                [r["name"], tg, r["phone"], r["day"], r["start_time"], r["end_time"], svc]
            )
        content = output.getvalue().encode("utf-8")
        fname = "export_employees.csv"
    else:
        grouped: dict[str, dict] = {}
        for r in all_rows:
            name = r["name"]
            if name not in grouped:
                grouped[name] = {
                    "name": name,
                    "telegram_id": r["telegram_id"],
                    "phone": r["phone"],
                    "services": r["services"],
                    "schedule": [],
                }
            if r["day"] != "":
                grouped[name]["schedule"].append(
                    {
                        "day": r["day"],
                        "start_time": r["start_time"],
                        "end_time": r["end_time"],
                    }
                )
        content = json.dumps(list(grouped.values()), indent=2, ensure_ascii=False).encode("utf-8")
        fname = "export_employees.json"

    await update.message.reply_document(
        document=io.BytesIO(content),
        filename=fname,
        caption=f"Exportovanih zaposlenih: {len(all_rows)}",
    )


async def cmd_import_log(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ImportLog)
            .where(ImportLog.owner_id == owner_id)
            .order_by(ImportLog.id.desc())
            .limit(10)
        )
        logs = result.scalars().all()

    if not logs:
        await update.message.reply_text("Nema istorije importa.")
        return

    lines = ["Istorija importa:", ""]
    for log in logs:
        status_icon = (
            "✅"
            if log.status == "completed"
            else "❌"
            if log.status == "failed"
            else "↩️"
            if log.status == "rolled_back"
            else "⏳"
        )
        lines.append(
            f"{status_icon} #{log.id} — {log.filename} ({log.format.upper()})\n"
            f"   {log.imported_employees} zaposlenih, {log.imported_schedules} radnih dana\n"
            f"   {log.mode.title()}, {'Strict' if log.strict_mode else 'Lenient'}\n"
            f"   {log.created_at.strftime('%d.%m.%Y %H:%M')}"
        )
    await update.message.reply_text("\n".join(lines))


async def cmd_undo_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    if not context.args:
        await update.message.reply_text("Koristi: /ponisti_import <id_importa>")
        return

    try:
        log_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID mora biti broj.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ImportLog).where(
                ImportLog.id == log_id,
                ImportLog.owner_id == owner_id,
            )
        )
        log = result.scalar_one_or_none()

    if not log:
        await update.message.reply_text(f"Import #{log_id} nije pronadjen.")
        return

    if log.status == "rolled_back":
        await update.message.reply_text(f"Import #{log_id} je vec ponisten.")
        return

    count = await undo_import_async(log, sm)
    await update.message.reply_text(f"Import #{log_id} ponisten.\nVraceno {count} zaposlenih.")


import_handler = CommandHandler("import", cmd_import)
import_callback_handler = CallbackQueryHandler(handle_import_callback, pattern=r"^import_")
import_file_handler = MessageHandler(filters.Document.ALL, handle_import_file)
export_handler = CommandHandler("export", cmd_export)
template_csv_handler = CommandHandler("template_csv", cmd_template_csv)
template_json_handler = CommandHandler("template_json", cmd_template_json)
import_log_handler = CommandHandler("import_log", cmd_import_log)
undo_import_handler = CommandHandler("ponisti_import", cmd_undo_import)
