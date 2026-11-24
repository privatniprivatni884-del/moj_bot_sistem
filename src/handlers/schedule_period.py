from __future__ import annotations

import logging
from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.config import load_config
from src.models.child import Appointment, ClientHistory
from src.services.schedule_override_core import _apply_period, _get_owner_db_id

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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


async def _handle_period_reason(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data:
        return False
    pending = context.user_data.get("_np_pending")
    if not pending:
        context.user_data.pop("_await_schedule_input", None)
        return False
    if not update.message or not update.message.text:
        return False
    raw = (update.message.text or "").strip()
    reason = "" if raw == "-" else raw[:200]
    context.user_data["_await_schedule_input"] = None
    context.user_data["_np_pending"] = {**pending, "reason": reason}
    start_date, end_date = pending["start"], pending["end"]
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ Potvrdi", callback_data="np_confirm"),
                InlineKeyboardButton("❌ Odustani", callback_data="np_cancel"),
            ]
        ]
    )
    text = f"📅 Period: {start_date.strftime('%d.%m.%Y')} — {end_date.strftime('%d.%m.%Y')}"
    if reason:
        text += f"\nRazlog: {reason}"
    if update.message:
        await update.message.reply_text(text + "\n\nPotvrdi?", reply_markup=kb)
    return True


async def handle_period_confirm_callback(update, context) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not context.user_data:
        return
    pending = context.user_data.pop("_np_pending", None)
    context.user_data.pop("_await_schedule_input", None)
    if not pending or query.data != "np_confirm":
        await query.edit_message_text("Otkazano.")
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
    start_date, end_date = pending["start"], pending["end"]
    reason = pending.get("reason", "")
    count = await _apply_period(sm, owner_id, start_date, end_date, reason)
    notified = await _notify_clients_about_period(
        sm, owner_id, start_date, end_date, reason, context
    )
    msg = f"📅 {count} dana ({start_date.strftime('%d.%m.%Y')} — {end_date.strftime('%d.%m.%Y')}) označeno kao neradno."
    if reason:
        msg += f"\nRazlog: {reason}"
    if notified:
        msg += f"\n\nObavešteno {notified} klijenata."
    await query.edit_message_text(msg)
