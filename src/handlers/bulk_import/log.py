from __future__ import annotations

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.handlers.bulk_import.core import _get_owner_id
from src.models.child import ImportLog


async def cmd_import_log(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    from src.handlers.bulk_import import _get_owner_db_id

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

    from src.handlers.bulk_import import _get_owner_db_id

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

    from src.handlers.bulk_import import undo_import_async

    count = await undo_import_async(log, sm)
    await update.message.reply_text(f"Import #{log_id} ponisten.\nVraceno {count} zaposlenih.")
