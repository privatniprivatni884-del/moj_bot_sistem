from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.father.selfimprove.detect import GapProposal

logger = logging.getLogger(__name__)


def _suggestion_text(proposal: GapProposal) -> str:
    s = proposal.suggestion
    if proposal.gap_type == "service":
        parts = [s.get("name", "")]
        if s.get("price"):
            parts.append(f"{s['price']} RSD")
        if s.get("duration_minutes"):
            parts.append(f"{s['duration_minutes']} min")
        return " — ".join(p for p in parts if p)
    if proposal.gap_type == "kb_answer":
        return s.get("answer", "")
    return " / ".join(f"{k}: {v}" for k, v in s.items() if v)


async def notify_owner_proposal(
    app, decision_id: int, proposal: GapProposal, verdict: str, reasons: list[str] | None = None
) -> bool:
    bot = app.get("_telegram_bot")
    owner_id = app.get("_owner_id")
    if not bot or not owner_id:
        logger.warning("Godfather bot/owner not ready — cannot notify proposal %d", decision_id)
        return False

    analysis = f"[Analiza: {verdict}]"
    if reasons:
        analysis = f"[Analiza: {verdict} \u2014 {', '.join(reasons)}]"
    repeats = proposal.suggestion.get("repeat_count", 1)
    plural = "" if repeats == 1 else f" ({repeats} klijenta pitalo isto)"
    text = (
        f"\U0001f4a1 Predlog za poboljšanje:\n"
        f"{proposal.summary}{plural}\n"
        f"Predlog: {_suggestion_text(proposal)}\n"
        f"{analysis}"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("\u2705 Potvrdi", callback_data=f"gap_approve:{decision_id}")],
        [InlineKeyboardButton("\u270f\ufe0f Izmeni", callback_data=f"gap_edit:{decision_id}")],
        [InlineKeyboardButton("\u274c Odbaci", callback_data=f"gap_reject:{decision_id}")],
    ])
    await bot.send_message(chat_id=owner_id, text=text, reply_markup=kb)
    return True
