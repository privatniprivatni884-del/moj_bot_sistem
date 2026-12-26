"""Zajednički bot_id guard (GR-4/F2.4; debt-sweep Task 8).

Inline kopije ("bot_id = context.bot_data.get(...); if None: raise
RuntimeError") rasute po handlerima → jedan izvor. Poruka i tip izuzetka
NEPROMIJENJENI (test_loud_bot_id i ostali asertiraju tačan string).
"""

from __future__ import annotations

from telegram.ext import ContextTypes


def require_bot_id(context: ContextTypes.DEFAULT_TYPE) -> str:
    """Eksplicitan bot_id — bez tihog 'config' fallbacka (GR-4)."""
    bot_id = context.bot_data.get("_bot_id")
    if bot_id is None:
        raise RuntimeError("bot_id nije postavljen")
    return bot_id
