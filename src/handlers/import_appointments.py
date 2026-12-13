from __future__ import annotations

import io
import json
from typing import TYPE_CHECKING

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from src.handlers.bulk_import.core import _format_errors, _get_owner_db_id, _get_owner_id
from src.handlers.errors import format_error
from src.models.child import ImportAppointmentLog
from src.services.importer_appointments import (
    import_appointments,
    parse_appointment_csv,
    parse_appointment_json,
    undo_import,
    validate_appointment_rows,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession  # noqa: F401

logger = __import__("logging").getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


async def cmd_import_appointments(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    keyboard = [
        [InlineKeyboardButton(_label("template_csv"), callback_data="import_appointment_template_csv")],
        [InlineKeyboardButton(_label("template_json"), callback_data="import_appointment_template_json")],
        [InlineKeyboardButton(_label("help_guide"), callback_data="import_appointment_help")],
    ]
    await update.message.reply_text(
        "Import termina\n\n"
        "Posalji mi CSV ili JSON fajl sa terminima.\n"
        "Ako nemas fajl, klikni dugme ispod da dobijes template.",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


async def handle_import_appointment_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()

    if not query.data:
        return
    if not context.user_data:
        return

    if query.data == "import_appointment_template_csv":
        if query.message:
            await _send_template_csv(query.message, context)
    elif query.data == "import_appointment_template_json":
        if query.message:
            await _send_template_json(query.message, context)
    elif query.data == "import_appointment_help":
        await query.edit_message_text(
            "Kako da napravim fajl?\n\n"
            "1. Otvorite template u Excel-u ili editoru\n"
            "2. Popunite podatke (jedan red po terminu)\n"
            "3. Sacuvajte kao CSV ili JSON\n"
            "4. Posaljite fajl nazad botu\n\n"
            "Bitno: UTF-8 encoding, zarez kao delimiter za CSV."
        )
    elif query.data == "import_appointment_confirm":
        await _do_appointment_import(query, context)
    elif query.data == "import_appointment_cancel":
        context.user_data.pop("import_appointment_data", None)
        await query.edit_message_text("Import termina otkazan.")


async def _send_template_csv(message, context: ContextTypes.DEFAULT_TYPE) -> None:
    header = "client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status"
    template = header + "\n" + ",".join([""] * 11)
    await message.reply_document(
        document=io.BytesIO(template.encode("utf-8")),
        filename="template_termini.csv",
        caption="Popuni ovaj fajl i posalji nazad.",
    )


async def _send_template_json(message, context: ContextTypes.DEFAULT_TYPE) -> None:
    template = json.dumps(
        [
            {
                "client_name": "",
                "client_phone": "",
                "client_telegram_id": None,
                "service_name": "",
                "employee_name": "",
                "date": "2026-01-01",
                "start_time": "10:00",
                "end_time": "10:30",
                "location": "",
                "extra_data": {},
                "status": "confirmed",
            }
        ],
        indent=2,
        ensure_ascii=False,
    )
    await message.reply_document(
        document=io.BytesIO(template.encode("utf-8")),
        filename="template_termini.json",
        caption="Popuni ovaj fajl i posalji nazad.",
    )


async def handle_import_appointment_file(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    if not update.message:
        return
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
        await update.message.reply_text("Podrzani formati: CSV (.csv) i JSON (.json).")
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
        logger.error("Failed to download appointment import file: %s", e)
        await update.message.reply_text("Greska pri preuzimanju fajla. Pokusaj ponovo.")
        return

    try:
        if is_csv:
            rows = parse_appointment_csv(content)
        else:
            rows = parse_appointment_json(content)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return

    if not rows:
        await update.message.reply_text("Fajl je prazan ili nema validnih redova.")
        return

    valid, errors, conflicts = await validate_appointment_rows(rows, owner_id, sm)

    if errors:
        err_text = _format_errors(errors)
        await update.message.reply_text(
            f"Pronadjeno {len(errors)} greske/a.\n\n{err_text}\n\n"
            f"Popravi greske i posalji fajl ponovo."
        )
        return

    dates = [r.get("date", "") for r in valid if r.get("date")]
    min_date = min(dates) if dates else "?"
    max_date = max(dates) if dates else "?"
    svc_names = sorted(set(r.get("service_name", "") for r in valid if r.get("service_name")))

    if context.user_data is not None:
        context.user_data["import_appointment_data"] = {
            "rows": valid,
            "owner_id": owner_id,
            "filename": file_name,
            "format": "csv" if is_csv else "json",
        }

    preview = (
        f"Validacija uspesna!\n\n"
        f"Termina: {len(valid)}\n"
        f"Datumi: {min_date} - {max_date}\n"
        f"Usluge: {', '.join(svc_names[:10])}"
    )
    if len(svc_names) > 10:
        preview += f" (+ jos {len(svc_names) - 10})"

    conflicts_text = ""
    if conflicts:
        conflicts_text = f"\n\n⚠️ {len(conflicts)} potencijalnih konflikata (isti termin)."
        preview += conflicts_text

    keyboard = [
        [InlineKeyboardButton(_label("import_action"), callback_data="import_appointment_confirm")],
        [InlineKeyboardButton(_label("cancel_action"), callback_data="import_appointment_cancel")],
    ]
    if update.message:
        await update.message.reply_text(
            preview,
            reply_markup=InlineKeyboardMarkup(keyboard),
        )


async def _do_appointment_import(query, context: ContextTypes.DEFAULT_TYPE) -> None:
    if context.user_data is None:
        await query.edit_message_text("Nema podataka za import. Pokreni /import_termini.")
        return
    data = context.user_data.pop("import_appointment_data", None)
    if not data:
        await query.edit_message_text("Nema podataka za import. Pokreni /import_termini.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greska: baza nije dostupna.")
        return

    try:
        log = ImportAppointmentLog(
            owner_id=data["owner_id"],
            filename=data.get("filename", ""),
            format=data.get("format", "csv"),
            mode="merge",
            status="pending",
            total_rows=len(data["rows"]),
        )
        async with sm() as session:
            session.add(log)
            await session.flush()
            log_id = log.id

            created_ids, errors = await import_appointments(
                data["rows"],
                data["owner_id"],
                sm,
                log_id=log_id,
            )

        if errors:
            err_text = _format_errors(errors)
            await query.edit_message_text(
                f"Import zavrsen sa greskama.\n"
                f"Uvezeno: {len(created_ids)} termina\n"
                f"Gresaka: {len(errors)}\n\n"
                f"{err_text}\n\n"
                f"Log ID: #{log_id}\n"
                f"Ponisti: /ponisti_import_termina {log_id}"
            )
        else:
            await query.edit_message_text(
                f"Uspesno uvezeno {len(created_ids)} termina!\n"
                f"Log ID: #{log_id}\n"
                f"Ponisti: /ponisti_import_termina {log_id}"
            )
    except Exception as e:
        logger.error("Appointment import failed: %s", e)
        await query.edit_message_text("Greska pri importu termina. Pokusaj ponovo.")


async def cmd_appointment_import_log(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    if update.effective_user is None:
        await update.message.reply_text("Greska: korisnik nije pronadjen.")
        return
    owner_id = await _get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    async with sm() as session:
        from sqlalchemy import select

        result = await session.execute(
            select(ImportAppointmentLog)
            .where(ImportAppointmentLog.owner_id == owner_id)
            .order_by(ImportAppointmentLog.id.desc())
            .limit(10)
        )
        logs = result.scalars().all()

    if not logs:
        await update.message.reply_text("Nema istorije importa termina.")
        return

    lines = ["Istorija importa termina:", ""]
    for log in logs:
        status_icon = (
            "✅"
            if log.status == "completed"
            else "❌"
            if log.status == "failed"
            else "↩️"
            if log.status == "reverted"
            else "⏳"
        )
        lines.append(
            f"{status_icon} #{log.id} — {log.filename} ({log.format.upper()})\n"
            f"   {log.imported_appointments} termina od {log.total_rows} redova\n"
            f"   {log.created_at.strftime('%d.%m.%Y %H:%M')}"
        )
    await update.message.reply_text("\n".join(lines))


async def cmd_undo_appointment_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    if not context.args:
        await update.message.reply_text(
            format_error(
                "Neispravan format.",
                "/ponisti_import_termina <id_importa>",
                "/ponisti_import_termina 5",
            )
        )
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

    count = await undo_import(log_id, sm)
    if count == 0:
        await update.message.reply_text(f"Import #{log_id} nije pronadjen ili je vec ponisten.")
    else:
        await update.message.reply_text(f"Import #{log_id} ponisten.\nObrisano {count} termina.")


handle_import_appointment_callback_handler = CallbackQueryHandler(
    handle_import_appointment_callback, pattern=r"^import_appointment_"
)
import_appointment_file_handler = MessageHandler(
    filters.Document.ALL, handle_import_appointment_file
)
