from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram.ext import ContextTypes

from src.config import load_config
from src.models.child import Owner

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


def _get_owner_id(context: ContextTypes.DEFAULT_TYPE) -> int:
    return load_config(context.bot_data.get("_bot_id", "config")).bot.owner_id


async def _get_owner_db_id(sm: async_sessionmaker[AsyncSession], owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


def _format_errors(errors: list[dict]) -> str:
    if not errors:
        return ""
    lines = ["Pronadene greske:", ""]
    for e in errors:
        hint = f"\n   {e['hint']}" if e.get("hint") else ""
        lines.append(f'Red {e["row"]}: "{e["field"]}" = "{e["value"]}" — {e["message"]}{hint}')
    return "\n".join(lines)


async def _do_import(query, context, mode: str, strict: bool) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greska: baza nije dostupna.")
        return

    data = context.user_data.get("import_data")
    if not data:
        await query.edit_message_text("Nema podataka za import.")
        return

    rows = data["rows"]
    owner_id = data["owner_id"]
    filename = data["filename"]
    etype = context.user_data.get("_import_type", "employees")

    if etype == "promotions":
        from src.services.importer import import_promotion_rows

        async with sm() as session:
            log = await session.run_sync(import_promotion_rows, rows, owner_id, filename=filename)
            await session.commit()
        msg = f"Promocija dodato: {log.imported_promotions}"
        await query.edit_message_text(msg)
        context.user_data.pop("import_data", None)
        return

    if etype == "services":
        from src.services.importer import import_service_rows

        async with sm() as session:
            log = await session.run_sync(import_service_rows, rows, owner_id, filename=filename)
            await session.commit()
        msg = f"Usluga dodato: {log.imported_services}"
        await query.edit_message_text(msg)
        context.user_data.pop("import_data", None)
        return

    from src.handlers.bulk_import import import_rows_async

    log = await import_rows_async(rows, owner_id, sm, mode=mode, strict=strict, filename=filename)

    if log.status == "failed":
        err_text = _format_errors(json.loads(log.errors_json)) if log.errors_json else ""
        await query.edit_message_text(
            f"Import nije uspeo.\n\n{err_text}" if err_text else "Import nije uspeo."
        )
    else:
        msg = (
            f"Import uspesan!\n\n"
            f"Zaposlenih dodato: {log.imported_employees}\n"
            f"Radnih dana: {log.imported_schedules}\n"
            f"Nacin: {'Merge' if mode == 'merge' else 'Replace'}\n"
        )
        await query.edit_message_text(msg)

    context.user_data.pop("import_data", None)
