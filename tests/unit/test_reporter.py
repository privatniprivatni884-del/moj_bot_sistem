from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.reporter import ReportData, generate_daily_report


class MockScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar(self):
        return self._value


async def _make_sm(scalars: list, clients: list | None = None):
    session = AsyncMock()
    session.scalar = AsyncMock(side_effect=scalars)

    exec_result = MagicMock()
    exec_result.scalars.return_value.all.return_value = clients or []
    session.execute = AsyncMock(return_value=exec_result)
    session.__aenter__.return_value = session

    sm = MagicMock()
    sm.return_value = session
    return sm


async def test_generates_report():
    sm = await _make_sm(
        [5, 2, 3, 1, 150.0, 2, 1, 1],
        [
            MagicMock(client_name="Marko", total_visits=5, total_spent=75.0),
            MagicMock(client_name="Ana", total_visits=3, total_spent=45.0),
        ],
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert isinstance(result, ReportData)
    assert "Dnevni izveštaj" in result.text
    assert result.total_appointments == 5
    assert result.cancellations == 2
    assert result.completed == 3
    assert result.no_shows == 1
    assert result.new_clients == 2
    assert result.revenue == 150.0


async def test_report_without_warnings():
    sm = await _make_sm([0, 0, 0, 0, 0.0, 0, 0, 0])

    result = await generate_daily_report(sm, owner_id=1)
    assert isinstance(result, ReportData)
    assert "Nepročitano" not in result.text


async def test_reports_no_db():
    result = await generate_daily_report(None, owner_id=1)
    assert isinstance(result, str)
    assert "nije dostupna" in result


async def test_daily_report_loop_sends_message():
    report_data = ReportData(text="test report", total_appointments=5)
    bot_mock = AsyncMock()
    app_mock = MagicMock()
    app_mock.bot = bot_mock
    app_mock.bot_data = {
        "_owner_id": 12345,
        "_sessionmaker": MagicMock(),
        "_owner_db_id": 1,
        "_bot_id": "test-bot",
    }

    with (
        patch("src.services.reporter.generate_daily_report", return_value=report_data),
        patch("src.services.reporter.asyncio.sleep", side_effect=[None, asyncio.CancelledError()]),
        patch("src.services.registry_client.send_report_to_father", new_callable=AsyncMock),
    ):
        from src.services.reporter import daily_report_loop

        with pytest.raises(asyncio.CancelledError):
            await daily_report_loop(app_mock)

    bot_mock.send_message.assert_awaited_once_with(chat_id=12345, text="test report")


async def test_daily_report_loop_skips_without_owner_id():
    app_mock = MagicMock()
    app_mock.bot_data = {}

    with (
        patch("src.services.reporter.asyncio.sleep", side_effect=[None, asyncio.CancelledError()]),
        patch("src.services.reporter.logger") as log_mock,
    ):
        from src.services.reporter import daily_report_loop

        with pytest.raises(asyncio.CancelledError):
            await daily_report_loop(app_mock)

    log_mock.warning.assert_called_once()
    assert "owner_id" in log_mock.warning.call_args[0][0]


async def test_daily_report_loop_sends_to_father_when_owner_message_fails():
    report_data = ReportData(text="test report", total_appointments=5)
    bot_mock = AsyncMock()
    bot_mock.send_message.side_effect = Exception("ConnectTimeout")
    app_mock = MagicMock()
    app_mock.bot = bot_mock
    app_mock.bot_data = {
        "_owner_id": 12345,
        "_sessionmaker": MagicMock(),
        "_owner_db_id": 1,
        "_bot_id": "test-bot",
    }

    with (
        patch("src.services.reporter.generate_daily_report", return_value=report_data),
        patch("src.services.reporter.asyncio.sleep", side_effect=[None, asyncio.CancelledError()]),
        patch(
            "src.services.registry_client.send_report_to_father",
            new_callable=AsyncMock,
        ) as report_mock,
    ):
        from src.services.reporter import daily_report_loop

        with pytest.raises(asyncio.CancelledError):
            await daily_report_loop(app_mock)

    report_mock.assert_awaited_once()
    bot_mock.send_message.assert_awaited()


async def test_report_warnings_use_new_label():
    sm = await _make_sm([0, 0, 0, 0, 0.0, 0, 1, 0])

    result = await generate_daily_report(sm, owner_id=1)
    assert isinstance(result, ReportData)
    assert "📥 Neprepoznate poruke:" in result.text
    assert "Nepročitano" not in result.text
