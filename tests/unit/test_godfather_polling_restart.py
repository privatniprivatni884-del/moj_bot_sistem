"""DGR-72: `_telegram_bot_task` — auto-restart polling petlje.

Testira dve putanje bez pravog Telegrama:
1. graceful cancellation — updater/application se gase i `CancelledError` izlazi;
2. greška u `initialize()` — stara aplikacija se gasi, pravi se nova i polling
   se ponovo pokreće.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.bot import godfather as gf


def _fake_application() -> MagicMock:
    app = MagicMock()
    app.initialize = AsyncMock()
    app.start = AsyncMock()
    app.updater.start_polling = AsyncMock()
    app.updater.stop = AsyncMock()
    app.stop = AsyncMock()
    app.shutdown = AsyncMock()
    app.bot.set_my_commands = AsyncMock()
    app.bot_data = {}
    return app


def _fake_tg_application(*apps: MagicMock) -> MagicMock:
    builder = MagicMock()
    builder.token.return_value = builder
    builder.build.side_effect = list(apps) or [_fake_application()]
    fake = MagicMock()
    fake.builder.return_value = builder
    return fake


def _app_dict() -> dict:
    return {"_telegram_token": "1:token", "db_cfg": MagicMock(), "_owner_id": 7}


async def _sleep_cancels_on_polling(seconds: float) -> None:
    """`sleep(10)` (restart pauza) prolazi; `sleep(60)` (polling) prekida test."""
    if seconds >= 60:
        raise asyncio.CancelledError()


@pytest.mark.asyncio
async def test_graceful_cancel_stops_application():
    application = _fake_application()
    tg_app = _fake_tg_application(application)

    with (
        patch("telegram.ext.Application", tg_app),
        patch("src.godfather.telegram.register_handlers"),
        patch("src.godfather.telegram.kb_review.register_jobs"),
        patch("src.commands.registry.registry.for_bot", return_value=[]),
        patch("asyncio.sleep", _sleep_cancels_on_polling),
    ):
        with pytest.raises(asyncio.CancelledError):
            await gf._telegram_bot_task(_app_dict())

    application.initialize.assert_awaited_once()
    application.updater.start_polling.assert_awaited_once()
    application.updater.stop.assert_awaited_once()
    application.stop.assert_awaited_once()
    application.shutdown.assert_awaited_once()
    # cancel putanja ne pravi novu aplikaciju
    assert tg_app.builder.return_value.build.call_count == 1


@pytest.mark.asyncio
async def test_error_recreates_application():
    first = _fake_application()
    first.initialize.side_effect = [RuntimeError("boom"), None]
    second = _fake_application()
    tg_app = _fake_tg_application(first, second)

    with (
        patch("telegram.ext.Application", tg_app),
        patch("src.godfather.telegram.register_handlers"),
        patch("src.godfather.telegram.kb_review.register_jobs"),
        patch("src.commands.registry.registry.for_bot", return_value=[]),
        patch("asyncio.sleep", _sleep_cancels_on_polling),
    ):
        with pytest.raises(asyncio.CancelledError):
            await gf._telegram_bot_task(_app_dict())

    # stara aplikacija je ugašena, nova napravljena i pokrenuta
    first.updater.stop.assert_awaited()
    first.stop.assert_awaited()
    first.shutdown.assert_awaited()
    assert tg_app.builder.return_value.build.call_count == 2
    second.updater.start_polling.assert_awaited_once()
    # nova aplikacija dobija isti bot_data kontekst
    assert second.bot_data["db_cfg"] is not None
    assert second.bot_data["owner_id"] == 7
