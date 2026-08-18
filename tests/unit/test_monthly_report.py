from __future__ import annotations

import asyncio
from datetime import datetime as real_datetime
from datetime import timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.models.father import BotRegistry, MonthlyReport
from src.security import encrypt_token
from src.services.monthly_report import (
    _format_monthly_presek,
    _format_report,
    generate_and_send_monthly,
    monthly_report_loop,
)


def test_monthly_report_has_metric_columns():
    cols = {c.name for c in MonthlyReport.__table__.columns}
    for name in (
        "questions_total",
        "questions_answered",
        "clients_with_bookings",
        "clients_with_cancellations",
        "cancellation_rate",
        "visited_not_booked",
    ):
        assert name in cols, name


def test_format_report_shows_metrics():
    report = MagicMock(spec=MonthlyReport)
    report.month = "2026-07"
    report.total_appointments = 48
    report.total_revenue = 38400.0
    report.new_clients = 12
    report.returning_clients = 36
    report.questions_total = 9
    report.questions_answered = 7
    report.clients_with_bookings = 20
    report.clients_with_cancellations = 5
    report.cancellation_rate = 0.25
    report.visited_not_booked = 6

    text = _format_report(report, "Salon Ana")
    assert "Pitanja: 9 (odgovoreno 7)" in text
    assert "Klijenata sa zakazivanjem: 20" in text
    assert "Klijenata sa otkazom: 5" in text
    assert "Stopa otkaza: 25.0%" in text
    assert "Ušli, nisu zakazali: 6" in text


def test_format_report_cancellation_rate_none_uses_dash():
    report = MagicMock(spec=MonthlyReport)
    report.month = "2026-07"
    report.total_appointments = 0
    report.total_revenue = 0.0
    report.new_clients = 0
    report.returning_clients = 0
    report.questions_total = 0
    report.questions_answered = 0
    report.clients_with_bookings = 0
    report.clients_with_cancellations = 0
    report.cancellation_rate = None
    report.visited_not_booked = 0

    text = _format_report(report, "Salon Ana")
    assert "Stopa otkaza: —" in text


def test_format_report():
    report = MagicMock(spec=MonthlyReport)
    report.month = "2026-07"
    report.total_appointments = 48
    report.total_revenue = 38400.0
    report.new_clients = 12
    report.returning_clients = 36
    report.questions_total = 0
    report.questions_answered = 0
    report.clients_with_bookings = 0
    report.clients_with_cancellations = 0
    report.cancellation_rate = None
    report.visited_not_booked = 0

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
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test_db",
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
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test_db",
    )
    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"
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
        patch("src.services.monthly_report.send_telegram", return_value=True) as mock_send,
        patch(
            "src.services.monthly_report.compute_monthly_metrics",
            new=AsyncMock(return_value={
                "questions_total": 2,
                "questions_answered": 1,
                "clients_with_bookings": 3,
                "clients_with_cancellations": 1,
                "cancellation_rate": 1 / 3,
                "visited_not_booked": 4,
            }),
        ),
        patch(
            "src.services.monthly_report._format_monthly_presek",
            new=AsyncMock(return_value=None),
        ),
        patch.dict("os.environ", {"BOT_MASTER_KEY": "aa" * 32}),
    ):
        bot.token_encrypted = encrypt_token("real-token-123")
        result = await generate_and_send_monthly(db, bot, 2026, 7)

    assert result == "2026-07"
    mock_send.assert_awaited_once()
    sent_token, sent_owner, sent_text = mock_send.call_args[0]
    assert sent_token == "real-token-123"
    assert sent_owner == 12345
    assert "15000" in sent_text
    assert "test-bot" in sent_text
    session.add.assert_called_once()


@pytest.mark.asyncio
async def test_generate_and_send_failed_delivery():
    db = DatabaseConfig(
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test_db",
    )
    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"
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
        patch("src.services.monthly_report.send_telegram", return_value=False) as mock_send,
        patch(
            "src.services.monthly_report.compute_monthly_metrics",
            new=AsyncMock(return_value={
                "questions_total": 2,
                "questions_answered": 1,
                "clients_with_bookings": 3,
                "clients_with_cancellations": 1,
                "cancellation_rate": 1 / 3,
                "visited_not_booked": 4,
            }),
        ),
        patch(
            "src.services.monthly_report._format_monthly_presek",
            new=AsyncMock(return_value=None),
        ),
        patch.dict("os.environ", {"BOT_MASTER_KEY": "aa" * 32}),
    ):
        bot.token_encrypted = encrypt_token("real-token-123")
        result = await generate_and_send_monthly(db, bot, 2026, 7)

    assert result is None
    mock_send.assert_awaited_once()
    sent_token = mock_send.call_args[0][0]
    assert sent_token == "real-token-123"


async def test_monthly_report_loop_skips_without_db_cfg():
    app_mock: dict = {}

    with patch(
        "src.services.monthly_report.asyncio.sleep",
        side_effect=[asyncio.sleep(0), asyncio.CancelledError()],
    ):
        task = asyncio.create_task(monthly_report_loop(app_mock))
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_monthly_report_loop_processes_bots_on_first_day():
    db_cfg = MagicMock(spec=DatabaseConfig)
    app = {"db_cfg": db_cfg}

    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"
    bot.token_encrypted = "fake:token"
    bot.owner_telegram_id = 12345

    bots_result = MagicMock()
    bots_result.scalars.return_value.all.return_value = [bot]

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=bots_result)

    sm = MagicMock(return_value=session)
    mock_gen = AsyncMock()
    sleep_count = 0
    real_sleep = asyncio.sleep

    async def sleep_controlled(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()
        await real_sleep(0)

    with (
        patch("src.services.monthly_report.asyncio.sleep", sleep_controlled),
        patch("src.services.monthly_report.datetime") as mock_dt,
        patch("src.services.monthly_report.get_sessionmaker", return_value=sm),
        patch("src.services.monthly_report.generate_and_send_monthly", mock_gen),
    ):
        mock_dt.now.return_value = real_datetime(2026, 7, 1, tzinfo=timezone.utc)

        task = asyncio.create_task(monthly_report_loop(app))
        await asyncio.wait([task])

    mock_gen.assert_awaited_once_with(db_cfg, bot, 2026, 6)


@pytest.mark.asyncio
async def test_monthly_report_loop_continues_on_exception():
    db_cfg = MagicMock(spec=DatabaseConfig)
    app = {"db_cfg": db_cfg}

    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"
    bot.token_encrypted = "fake:token"
    bot.owner_telegram_id = 12345

    bots_result = MagicMock()
    bots_result.scalars.return_value.all.return_value = [bot]

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = bots_result

    sm = MagicMock(return_value=session)

    with (
        patch(
            "src.services.monthly_report.asyncio.sleep",
            side_effect=[asyncio.sleep(0), asyncio.CancelledError()],
        ),
        patch("src.services.monthly_report.datetime") as mock_dt,
        patch("src.services.monthly_report.get_sessionmaker", return_value=sm),
        patch(
            "src.services.monthly_report.generate_and_send_monthly",
            side_effect=ValueError("db error"),
        ),
    ):
        mock_dt.now.return_value = real_datetime(2026, 7, 1, tzinfo=timezone.utc)

        task = asyncio.create_task(monthly_report_loop(app))
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


@pytest.mark.asyncio
async def test_generate_and_send_presek_failure_logs_warning():
    db = DatabaseConfig(
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test_db",
    )
    bot = MagicMock(spec=BotRegistry)
    bot.bot_id = "test-bot"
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
        patch(
            "src.services.monthly_report.send_telegram",
            side_effect=[True, False],
        ) as mock_send,
        patch(
            "src.services.monthly_report.compute_monthly_metrics",
            new=AsyncMock(return_value={
                "questions_total": 2,
                "questions_answered": 1,
                "clients_with_bookings": 3,
                "clients_with_cancellations": 1,
                "cancellation_rate": 1 / 3,
                "visited_not_booked": 4,
            }),
        ),
        patch(
            "src.services.monthly_report._format_monthly_presek",
            new=AsyncMock(return_value="presek text"),
        ),
        patch("src.services.monthly_report.logger") as log_mock,
        patch.dict("os.environ", {"BOT_MASTER_KEY": "aa" * 32}),
    ):
        bot.token_encrypted = encrypt_token("real-token-123")
        result = await generate_and_send_monthly(db, bot, 2026, 7)

    assert result == "2026-07"
    assert mock_send.await_count == 2
    assert log_mock.warning.called
    assert any("presek" in str(args) for args in log_mock.warning.call_args_list)


async def test_format_monthly_presek_groups_and_counts():
    rows = [
        ("kada imate slobodan termin", 3, 2),
        ("koliko kosta sisanje", 1, 0),
    ]
    result = MagicMock()
    result.all.return_value = rows
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    text = await _format_monthly_presek(sm, "test-bot", 2026, 7)

    assert text is not None
    assert "Mesečni pregled pitanja" in text
    assert "2026-07" in text
    assert "3x" in text and "kada imate slobodan termin" in text
    assert "2 odgovoreno" in text
    assert "1x" in text and "koliko kosta sisanje" in text


async def test_format_monthly_presek_none_when_no_rows():
    result = MagicMock()
    result.all.return_value = []
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    text = await _format_monthly_presek(sm, "test-bot", 2026, 7)
    assert text is None
