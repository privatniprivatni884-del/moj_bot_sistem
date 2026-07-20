from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from src.config import load_config

logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("\u017div sam")


async def health(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("OK")


def build_app(bot_id: str) -> Application:
    cfg = load_config(bot_id)
    app = (
        Application.builder()
        .token(cfg.bot.token)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("health", health))
    return app


def main(bot_id: str | None = None) -> None:
    import sys

    if bot_id is None:
        bot_id = sys.argv[1] if len(sys.argv) > 1 else "config"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    try:
        app = build_app(bot_id)
        logger.info("Bot %s starting...", bot_id)
        app.run_polling()
    except Exception:
        logger.exception("Bot %s failed to start", bot_id)
        raise


if __name__ == "__main__":
    main()
