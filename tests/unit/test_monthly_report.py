from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.models.father import BotRegistry, MonthlyReport
from src.services.monthly_report import (
    _format_report,
    generate_and_send_monthly,
)


def test_format_report():
    report = MagicMock(spec=MonthlyReport)
    report.month = "2026-07"
    report.total_appointments = 48
    report.total_revenue = 38400.0
    report.new_clients = 12
    report.returning_clients = 36

    text = _format_report(report, "Salon Ana")
    assert "MESEČNI IZVEŠTAJ" in text
    assert "Salon Ana" in text
    assert "48" in text
    assert "38400" in text
    assert "12" in text
    assert "36" in text


@pytest.mark.asyncio
async def test_generate_and_send_skips_when_exists():
    db = DatabaseConfig(
        host="localhost", port=5432, user="bot",
        password="test", database="test_db",
    )
    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"

    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = MagicMock(spec=MonthlyReport)

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=mock_result)

    sm = MagicMock(return_value=session)

    with patch("src.services.monthly_report.get_sessionmaker", return_value=sm):
        result = await generate_and_send_monthly(db, bot, 2026, 7)

    assert result is None
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_generate_and_send_aggregates_and_sends():
    db = DatabaseConfig(
        host="localhost", port=5432, user="bot",
        password="test", database="test_db",
    )
    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"
    bot.token_encrypted = "fake:token"
    bot.owner_telegram_id = 12345

    first = MagicMock()
    first.scalar_one_or_none.return_value = None
    second = MagicMock()
    second.one.return_value = (20, 15000.0, 5)

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(side_effect=[first, second])

    sm = MagicMock(return_value=session)

    with (
        patch("src.services.monthly_report.get_sessionmaker", return_value=sm),
        patch("src.services.monthly_report._send_telegram", return_value=True) as mock_send,
    ):
        result = await generate_and_send_monthly(db, bot, 2026, 7)

    assert result == "2026-07"
    mock_send.assert_awaited_once()
    sent_text = mock_send.call_args[0][2]
    assert "15000" in sent_text
    assert "test-bot" in sent_text
    session.add.assert_called_once()


@pytest.mark.asyncio
async def test_generate_and_send_failed_delivery():
    db = DatabaseConfig(
        host="localhost", port=5432, user="bot",
        password="test", database="test_db",
    )
    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"
    bot.token_encrypted = "fake:token"
    bot.owner_telegram_id = 12345

    first = MagicMock()
    first.scalar_one_or_none.return_value = None
    second = MagicMock()
    second.one.return_value = (10, 5000.0, 3)

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(side_effect=[first, second])

    sm = MagicMock(return_value=session)

    with (
        patch("src.services.monthly_report.get_sessionmaker", return_value=sm),
        patch("src.services.monthly_report._send_telegram", return_value=False) as mock_send,
    ):
        result = await generate_and_send_monthly(db, bot, 2026, 7)

    assert result is None
    mock_send.assert_awaited_once()
