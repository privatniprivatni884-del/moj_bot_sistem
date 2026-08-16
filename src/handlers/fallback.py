from __future__ import annotations

import logging
import os

import httpx
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

from src.config import load_config
from src.services.help import is_help_enabled

logger = logging.getLogger(__name__)

FATHER_FALLBACK_URL = "http://127.0.0.1:8001/api/fallback"

_UNAVAILABLE_TEXT = (
    "Trenutno ne mogu da obradim poruku. Probajte malo kasnije ili koristite meni."
)


async def _resolve_role(user_id: int, owner_id: int, sm) -> str:
    if user_id == owner_id:
        return "owner"
    if sm is None:
        return "client"
    try:
        from sqlalchemy import select

        from src.models.child import Employee

        async with sm() as session:
            result = await session.execute(
                select(Employee).where(
                    Employee.telegram_id == user_id, Employee.is_active
                )
            )
            if result.scalars().first():
                return "employee"
    except Exception:
        logger.exception("Failed to resolve employee role (user_id=%s)", user_id)
    return "client"


async def handle_fallback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    if not text:
        return

    bot_id = context.bot_data.get("_bot_id", "config")
    user = update.effective_user
    if not user:
        return

    cfg = load_config(bot_id)

    sm = context.bot_data.get("_sessionmaker")
    role = await _resolve_role(user.id, cfg.bot.owner_id, sm)

    from src.handlers.unmet_demand import log_unmet_demand

    try:
        await log_unmet_demand(context, user.id, text.strip())
    except Exception:
        logger.exception("Failed to log unmet demand (bot_id=%s)", bot_id)

    master_key = os.environ.get("BOT_MASTER_KEY", "")
    headers = {"X-API-Key": master_key} if master_key else {}

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                FATHER_FALLBACK_URL,
                json={
                    "bot_id": bot_id,
                    "text": text,
                    "sender_id": user.id,
                    "sender_name": user.full_name or "",
                    "role": role,
                    "help_enabled": is_help_enabled(context),
                },
                headers=headers,
            )
            if resp.status_code != 200:
                logger.warning("Father returned status %d for %s", resp.status_code, bot_id)
                await update.message.reply_text(_UNAVAILABLE_TEXT)
                return
            result = resp.json()
    except httpx.ConnectError:
        logger.warning("Father fallback unreachable (bot_id=%s)", bot_id)
        await update.message.reply_text(_UNAVAILABLE_TEXT)
        return
    except Exception:
        logger.exception("Father fallback error (bot_id=%s)", bot_id)
        await update.message.reply_text(_UNAVAILABLE_TEXT)
        return

    response_text = result.get("text", "")
    answer_type = result.get("type", "answer")

    if answer_type in ("unknown", "out_of_domain") and result.get("escalate", False):
        from src.handlers.questions import escalate_question

        try:
            escalated = await escalate_question(context, user, text.strip(), result)
        except Exception:
            logger.exception("Failed to escalate question (bot_id=%s)", bot_id)
            escalated = False
        if escalated:
            await update.message.reply_text(
                "Prosleđujem vaše pitanje vlasniku, javićemo se. 🙌"
            )
            return

    if response_text:
        await update.message.reply_text(response_text)


fallback_handler = MessageHandler(
    filters.TEXT & ~filters.COMMAND,
    handle_fallback,
)
