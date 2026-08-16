from __future__ import annotations

import asyncio
import logging
from unittest.mock import MagicMock, patch

from telegram import Update
from telegram.ext import Application, ContextTypes

from src.bot.child.error_handler import error_handler


def test_error_handler_logs_error():
    logger = logging.getLogger("src.bot.child.error_handler")
    records = []
    handler = logging.Handler()
    handler.emit = lambda record: records.append(record)
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)

    try:
        app = Application.builder().token("fake:token").build()
        context = ContextTypes.DEFAULT_TYPE(app)
        context.error = RuntimeError("boom")
        asyncio.run(error_handler(Update(update_id=1), context))
    finally:
        logger.removeHandler(handler)

    assert records, "error_handler nije logovao gresku"


def test_build_app_registers_error_handler():
    from src.bot.child.main import build_app

    cfg = MagicMock()
    cfg.bot.token = "fake:token"
    cfg.bot.owner_id = 123
    cfg.bot.services = []
    cfg.bot.schedule = []
    cfg.bot.locations = {}
    cfg.database = MagicMock()

    with patch("src.bot.child.load_config", return_value=cfg):
        app = build_app("test")
    assert app.error_handlers, "build_app mora registrovati error handler"
