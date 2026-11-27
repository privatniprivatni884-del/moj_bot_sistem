from __future__ import annotations

import json
import logging

from sqlalchemy import select
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from src.crews.father.db import log_decision_event
from src.crews.godfather.db import update_decision_status
from src.database import get_sessionmaker
from src.father.selfimprove.apply import apply_proposal
from src.godfather.telegram.auth import require_owner
from src.models.father import AiDecision

logger = logging.getLogger(__name__)


async def _load_decision(context, decision_id: int) -> dict | None:
    sm = get_sessionmaker(context.application.bot_data.get("db_cfg"))
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == decision_id))
        ).scalar_one_or_none()
        if not dec:
            return None
        details = json.loads(dec.details or "{}") if isinstance(dec.details, str) else (dec.details or {})
        return {
            "reviewed_by": dec.reviewed_by,
            "human_override": dec.human_override,
            "executed_at": dec.executed_at,
            "id": dec.id,
            "details": dec.details,
            "solution": dec.solution,
            "status": dec.status,
            "source_bot_id": details.get("source_bot_id"),
        }


async def _update_decision_details(context, decision_id: int, details: dict) -> None:
    sm = get_sessionmaker(context.application.bot_data.get("db_cfg"))
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        if dec:
            dec.details = json.dumps(details)
            if dec.decision_type == "content_gap":
                name = details.get("name") or details.get("question") or ""
                bot_id = details.get("source_bot_id") or ""
                gap_key = f"{bot_id}:{details.get('gap_type')}:{name}"
                if gap_key != dec.gap_key:
                    dec.gap_key = gap_key
            await session.commit()


def _decision_keyboard(decision_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("\u2705 Potvrdi", callback_data=f"gap_approve:{decision_id}"),
                InlineKeyboardButton("\u270f\ufe0f Izmeni", callback_data=f"gap_edit:{decision_id}"),
                InlineKeyboardButton("\u274c Odbaci", callback_data=f"gap_reject:{decision_id}"),
            ]
        ]
    )


def _is_owner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    try:
        require_owner(update, context)
        return True
    except Exception:
        logger.warning("Non-owner attempted godfather callback", exc_info=True)
        return False


async def gap_approve_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        if query.message:
            await query.message.reply_text("Nisi vlasnik.")  # type: ignore[attr-defined]
        return
    if not query.data:
        return
    decision_id = int(query.data.split(":")[1])
    decision = await _load_decision(context, decision_id)
    if not decision:
        if query.message:
            await query.message.reply_text("Predlog ne postoji.")  # type: ignore[attr-defined]
        return
    if decision.get("status") != "pending":
        if query.message:
            await query.message.reply_text("Predlog je ve\u0107 obra\u0111en.")  # type: ignore[attr-defined]
        return
    bot_id = decision["source_bot_id"]
    if not bot_id:
        if query.message:
            await query.message.reply_text("Predlog nema source bot.")  # type: ignore[attr-defined]
        return
    ok, msg = await apply_proposal(bot_id, decision)
    if ok:
        await update_decision_status(
            context.application.bot_data.get("db_cfg"), decision_id, "applied", "owner"
        )
        await log_decision_event(
            context.application.bot_data.get("db_cfg"),
            decision_id,
            "applied",
            "owner",
            new_status="applied",
        )
        if query.message:
            await query.message.reply_text(f"\u2705 {msg}.")  # type: ignore[attr-defined]
        return
    if "ve\u0107 postoji" in msg:
        await update_decision_status(
            context.application.bot_data.get("db_cfg"), decision_id, "rejected", "owner"
        )
        await log_decision_event(
            context.application.bot_data.get("db_cfg"),
            decision_id,
            "conflict",
            "owner",
            new_status="rejected",
        )
        if query.message:
            await query.message.reply_text(f"\u274c {msg}.")  # type: ignore[attr-defined]
        return
    if query.message:
        await query.message.reply_text(f"\u270f\ufe0f Izmenite predlog i poku\u0161ajte ponovo: {msg}")  # type: ignore[attr-defined]


async def gap_reject_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        if query.message:
            await query.message.reply_text("Nisi vlasnik.")  # type: ignore[attr-defined]
        return
    if not query.data:
        return
    decision_id = int(query.data.split(":")[1])
    await update_decision_status(
        context.application.bot_data.get("db_cfg"), decision_id, "rejected", "owner"
    )
    await log_decision_event(
        context.application.bot_data.get("db_cfg"),
        decision_id,
        "rejected",
        "owner",
        new_status="rejected",
    )
    if query.message:
        await query.message.reply_text("Odbijeno.")  # type: ignore[attr-defined]


async def gap_edit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.callback_query:
        return
    query = update.callback_query
    await query.answer()
    if not _is_owner(update, context):
        if query.message:
            await query.message.reply_text("Nisi vlasnik.")  # type: ignore[attr-defined]
        return
    if not query.data:
        return
    decision_id = int(query.data.split(":")[1])
    if context.user_data:
        context.user_data["gap_edit_id"] = decision_id
    if query.message:
        await query.message.reply_text("Unesite izmenu (npr. ime cena trajanje):")  # type: ignore[attr-defined]


async def gap_edit_text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update, context):
        if update.message:
            await update.message.reply_text("Nisi vlasnik.")  # type: ignore[attr-defined]
        return
    if not context.user_data:
        return
    decision_id = context.user_data.get("gap_edit_id")
    if not decision_id:
        if update.message:
            await update.message.reply_text("Nema aktivne izmene.")  # type: ignore[attr-defined]
        return
    if not update.message or not update.message.text:
        return

    parts = update.message.text.strip().split()
    if len(parts) < 3:
        if update.message:
            await update.message.reply_text("Format: ime cena trajanje")  # type: ignore[attr-defined]
        return
    name = parts[0]
    try:
        price = int(parts[1])
        duration = int(parts[2])
    except (ValueError, TypeError):
        if update.message:
            await update.message.reply_text("Cena i trajanje moraju biti brojevi.")  # type: ignore[attr-defined]
        return
    if price <= 0 or duration <= 0:
        if update.message:
            await update.message.reply_text("Cena i trajanje moraju biti ve\u0107i od 0.")  # type: ignore[attr-defined]
        return

    decision = await _load_decision(context, int(decision_id))
    if not decision:
        if update.message:
            await update.message.reply_text("Predlog ne postoji.")  # type: ignore[attr-defined]
        return
    details = json.loads(decision["details"]) if isinstance(decision["details"], str) else (decision["details"] or {})
    details["name"] = name
    details["price"] = price
    details["duration_minutes"] = duration
    await _update_decision_details(context, int(decision_id), details)
    context.user_data.pop("gap_edit_id", None)

    text = (
        f"\U0001f4a1 Azuriran predlog:\n"
        f"Predlog: {name} \u2014 {price} RSD \u2014 {duration} min\n"
    )
    if update.message:
        await update.message.reply_text(text, reply_markup=_decision_keyboard(int(decision_id)))  # type: ignore[attr-defined]
