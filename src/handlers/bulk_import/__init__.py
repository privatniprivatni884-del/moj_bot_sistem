from __future__ import annotations

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from src.config import load_config  # noqa: F401
from src.handlers.bulk_import.core import (
    _do_import,
    _format_errors,
    _get_owner_db_id,
    _get_owner_id,
)
from src.handlers.bulk_import.export import cmd_export as cmd_export
from src.handlers.bulk_import.log import (
    cmd_import_log as cmd_import_log,
)
from src.handlers.bulk_import.log import (
    cmd_undo_import as cmd_undo_import,
)
from src.handlers.bulk_import.templates import _send_template_csv, _send_template_json
from src.models.child import Service
from src.services.importer import (
    export_promotions,  # noqa: F401
    export_services,  # noqa: F401
    import_rows_async,  # noqa: F401
    normalize_employee_rows,
    parse_csv,
    parse_json,
    undo_import_async,  # noqa: F401
    validate_rows,
)

logger = __import__("logging").getLogger(__name__)


def _label(key: str) -> str:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return BUTTON_LABELS[key]["sr"]


_IMPORT_MENU_TEXT = (
    "📥 Import podataka\n\n"
    "Izaberi sta zelis da uvezes. Dobicis template koji popunis i posaljes nazad."
)


def _import_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton(_label("import_employees"), callback_data="import_type_employees")],
        [InlineKeyboardButton(_label("import_promotions"), callback_data="import_type_promotions")],
        [InlineKeyboardButton(_label("import_services"), callback_data="import_type_services")],
        [InlineKeyboardButton(_label("help_guide"), callback_data="import_help")],
    ]
    return InlineKeyboardMarkup(keyboard)


async def cmd_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    await update.message.reply_text(_IMPORT_MENU_TEXT, reply_markup=_import_menu_keyboard())


async def handle_import_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()

    if not query.data:
        return
    if query.data.startswith("import_type_"):
        etype = query.data[len("import_type_") :]
        if context.user_data:
            context.user_data["_import_type"] = etype
        if query.message:
            await _send_template_csv(query.message, context, import_type=etype)
        return

    if query.data == "import_template_csv":
        if query.message:
            await _send_template_csv(query.message, context)
    elif query.data == "import_template_json":
        if query.message:
            await _send_template_json(query.message, context)
    elif query.data == "import_help":
        if query.message:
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
        if context.user_data:
            context.user_data.pop("import_data", None)
        if query.message:
            await query.edit_message_text("Import otkazan.")
    elif query.data == "import_menu":
        if context.user_data:
            context.user_data.pop("import_data", None)
        if query.message:
            await query.edit_message_text(_IMPORT_MENU_TEXT, reply_markup=_import_menu_keyboard())


async def handle_import_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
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

    etype = context.user_data.get("_import_type", "employees") if context.user_data else "employees"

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
        if context.user_data:
            context.user_data["import_data"] = {
                "rows": valid,
                "owner_id": owner_id,
                "filename": file_name,
                "format": "csv" if is_csv else "json",
            }
        keyboard = [
            [InlineKeyboardButton(_label("add"), callback_data="import_confirm")],
            [InlineKeyboardButton(_label("back"), callback_data="import_menu")],
            [InlineKeyboardButton(_label("cancel_action"), callback_data="import_cancel")],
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
        if context.user_data:
            context.user_data["import_data"] = {
                "rows": valid,
                "owner_id": owner_id,
                "filename": file_name,
                "format": "csv" if is_csv else "json",
            }
        keyboard = [
            [InlineKeyboardButton(_label("add"), callback_data="import_confirm")],
            [InlineKeyboardButton(_label("back"), callback_data="import_menu")],
            [InlineKeyboardButton(_label("cancel_action"), callback_data="import_cancel")],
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

    if context.user_data:
        context.user_data["import_data"] = {
            "rows": valid,
            "owner_id": owner_id,
            "filename": file_name,
            "format": "csv" if is_csv else "json",
        }

    keyboard = [
        [InlineKeyboardButton(_label("merge"), callback_data="import_confirm")],
        [InlineKeyboardButton(_label("replace"), callback_data="import_confirm_replace")],
        [InlineKeyboardButton(_label("merge_lenient"), callback_data="import_confirm_lenient")],
        [InlineKeyboardButton(_label("back"), callback_data="import_menu")],
        [InlineKeyboardButton(_label("cancel_action"), callback_data="import_cancel")],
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
    if not update.message:
        return
    import_type = context.user_data.get("_import_type", "employees") if context.user_data else "employees"
    await _send_template_csv(update.message, context, import_type=import_type)


async def cmd_template_json(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    await _send_template_json(update.message, context)


import_callback_handler = CallbackQueryHandler(
    handle_import_callback, pattern=r"^import_(?!appointment_)"
)
import_file_handler = MessageHandler(filters.Document.ALL, handle_import_file)
