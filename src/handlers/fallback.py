from __future__ import annotations

import logging

import httpx
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

logger = logging.getLogger(__name__)

FATHER_FALLBACK_URL = "http://127.0.0.1:8001/api/fallback"


async def handle_fallback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    if not text:
        return

    bot_id = context.bot_data.get("_bot_id", "config")

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                FATHER_FALLBACK_URL,
                json={
                    "bot_id": bot_id,
                    "text": text,
                },
            )
            if resp.status_code != 200:
                logger.warning("Father returned status %d for %s", resp.status_code, bot_id)
                return
            result = resp.json()
    except httpx.ConnectError:
        logger.warning("Father fallback unreachable (bot_id=%s)", bot_id)
        return
    except Exception:
        logger.exception("Father fallback error (bot_id=%s)", bot_id)
        return

    response_text = result.get("text", "")
    if response_text:
        await update.message.reply_text(response_text)


fallback_handler = MessageHandler(
    filters.TEXT & ~filters.COMMAND,
    handle_fallback,
)
