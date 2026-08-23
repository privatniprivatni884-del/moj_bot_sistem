from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.decorators.owner_check import require_owner
from src.handlers.report import cmd_daily_report


def _make_update(owner_id: int = 1) -> MagicMock:
    user = MagicMock()
    user.id = owner_id
    update = MagicMock()
    update.effective_user = user
    update.message.reply_text = AsyncMock()
    return update


def _make_context(
    sessionmaker=None,
    owner_db_id: int | None = 1,
    bot_id: str = "config",
) -> MagicMock:
    context = MagicMock()
    context.bot_data = {
        "_sessionmaker": sessionmaker,
        "_owner_db_id": owner_db_id,
        "_bot_id": bot_id,
    }
    return context


def _make_cfg(owner_id: int = 1) -> MagicMock:
    cfg = MagicMock()
    cfg.bot.owner_id = owner_id
    return cfg


async def test_rejects_non_owner():
    update = _make_update(owner_id=999)
    context = _make_context()

    with patch("src.decorators.owner_check.load_config", return_value=_make_cfg(owner_id=1)):
        await require_owner(cmd_daily_report)(update, context)

    update.message.reply_text.assert_awaited_once_with("Samo vlasnik može da koristi ovu komandu.")


async def test_errors_without_db():
    update = _make_update()
    context = _make_context(sessionmaker=None, owner_db_id=None)

    with patch("src.decorators.owner_check.load_config", return_value=_make_cfg()):
        await cmd_daily_report(update, context)

    update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


async def test_handles_string_report():
    update = _make_update()
    context = _make_context(sessionmaker=MagicMock())

    with (
        patch("src.decorators.owner_check.load_config", return_value=_make_cfg()),
        patch(
            "src.handlers.report.generate_daily_report",
            return_value="baza nije dostupna",
        ),
    ):
        await cmd_daily_report(update, context)

    update.message.reply_text.assert_awaited_once_with("baza nije dostupna")


async def test_sends_report_to_owner():
    report_mock = MagicMock()
    report_mock.text = "📊 Dnevni izveštaj"
    report_mock.total_appointments = 5
    report_mock.new_clients = 2
    report_mock.revenue = 150.0
    report_mock.no_shows = 0

    update = _make_update()
    context = _make_context(sessionmaker=MagicMock(), bot_id="test-bot")

    from src.config import DEFAULT_FATHER_API_URL

    cfg = _make_cfg()
    cfg.father.api_url = DEFAULT_FATHER_API_URL

    with (
        patch("src.decorators.owner_check.load_config", return_value=_make_cfg()),
        patch("src.handlers.report.load_config", return_value=cfg),
        patch(
            "src.handlers.report.generate_daily_report",
            return_value=report_mock,
        ),
        patch(
            "src.services.registry_client.send_report_to_father",
            new_callable=AsyncMock,
        ) as send_mock,
    ):
        await cmd_daily_report(update, context)

    update.message.reply_text.assert_awaited_once_with("📊 Dnevni izveštaj")
    send_mock.assert_awaited_once_with(
        "test-bot", 5, 2, 150.0, 0, father_api_url=DEFAULT_FATHER_API_URL
    )


@pytest.mark.asyncio
async def test_cmd_statistics_replies_with_report_text():
    from src.handlers.report import cmd_statistics

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1, "_bot_id": "config"}

    report = MagicMock()
    report.text = "📊 Statistika: 5 termina"
    with patch("src.handlers.report.generate_daily_report", new_callable=AsyncMock) as mock_gen:
        mock_gen.return_value = report
        await cmd_statistics(update, context)

    update.message.reply_text.assert_awaited_once_with("📊 Statistika: 5 termina")


@pytest.mark.asyncio
async def test_cmd_statistics_db_unavailable():
    from src.handlers.report import cmd_statistics

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.bot_data = {}
    await cmd_statistics(update, context)
    update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")
