from __future__ import annotations

import asyncio
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.reporter import (
    ReportData,
    generate_daily_questions_review,
    generate_daily_report,
)


class MockScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar(self):
        return self._value


async def _make_sm(scalars: list, clients: list | None = None):
    """Create mock session maker with scalar side effects.
    
    The scalars list should provide values for (in order):
    1. new_bookings
    2. cancellations
    3. completed
    4. no_shows
    5. scheduled_today_confirmed (RPT-2)
    6. total_appointments_for_today (RPT-2)
    7. total_spent
    8. new_clients_today
    9. unmet
    10. features
    
    If fewer than 10 values provided, pads with zeros for new queries.
    """
    # Pad scalars to 10 values for backward compatibility with old tests
    full_scalars = list(scalars) + [0] * max(0, 10 - len(scalars))
    
    session = AsyncMock()
    session.scalar = AsyncMock(side_effect=full_scalars)

    exec_result = MagicMock()
    exec_result.scalars.return_value.all.return_value = clients or []
    session.execute = AsyncMock(return_value=exec_result)
    session.__aenter__.return_value = session

    sm = MagicMock()
    sm.return_value = session
    return sm


async def _make_sm_with_visit_metrics(
    scalars: list,
    clients: list | None = None,
    visit_metrics: dict | None = None,
):
    """Extended mock that also handles visit_metrics compute call."""
    # Pad scalars to 10 values (old 8 + 2 new RPT-2 queries at the end)
    full_scalars = list(scalars) + [0] * max(0, 10 - len(scalars))
    
    session = AsyncMock()
    session.scalar = AsyncMock(side_effect=full_scalars)

    exec_result = MagicMock()
    exec_result.scalars.return_value.all.return_value = clients or []
    session.execute = AsyncMock(return_value=exec_result)
    session.__aenter__.return_value = session

    sm = MagicMock()
    sm.return_value = session

    if visit_metrics is not None:
        from src.father.visit_metrics import compute_visit_metrics

        original_compute = compute_visit_metrics

        async def mock_compute_visit_metrics(sm_inner, start, end):
            return visit_metrics

        import src.services.reporter as reporter_mod
        reporter_mod.compute_visit_metrics = mock_compute_visit_metrics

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
        patch(
            "src.services.reporter.generate_daily_questions_review",
            new_callable=AsyncMock,
            return_value=None,
        ),
        patch("src.services.reporter.asyncio.sleep", side_effect=[None, asyncio.CancelledError()]),
        patch("src.services.registry_client.send_report_to_father", new_callable=AsyncMock),
    ):
        from src.services.reporter import daily_report_loop

        with pytest.raises(asyncio.CancelledError):
            await daily_report_loop(app_mock)

    bot_mock.send_message.assert_awaited_once_with(chat_id=12345, text="test report")


async def test_daily_report_loop_sends_review_as_separate_message():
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
        patch(
            "src.services.reporter.generate_daily_questions_review",
            new_callable=AsyncMock,
            return_value="📥 Pregled pitanja",
        ),
        patch("src.services.reporter.asyncio.sleep", side_effect=[None, asyncio.CancelledError()]),
        patch("src.services.registry_client.send_report_to_father", new_callable=AsyncMock),
    ):
        from src.services.reporter import daily_report_loop

        with pytest.raises(asyncio.CancelledError):
            await daily_report_loop(app_mock)

    assert bot_mock.send_message.await_count == 2
    calls = [c.kwargs.get("text") for c in bot_mock.send_message.await_args_list]
    assert calls[0] == "test report"
    assert calls[1] == "📥 Pregled pitanja"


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
        patch(
            "src.services.reporter.generate_daily_questions_review",
            new_callable=AsyncMock,
            return_value=None,
        ),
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


async def test_daily_questions_review_groups_and_counts():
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

    text = await generate_daily_questions_review(sm, owner_id=1, today=date(2026, 8, 18))

    assert text is not None
    assert "Pregled pitanja" in text
    assert "3x" in text and "kada imate slobodan termin" in text
    assert "2 odgovoreno" in text
    assert "1x" in text and "koliko kosta sisanje" in text


async def test_daily_questions_review_none_when_no_rows():
    result = MagicMock()
    result.all.return_value = []
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    text = await generate_daily_questions_review(sm, owner_id=1, today=date(2026, 8, 18))
    assert text is None


async def test_daily_questions_review_none_without_sm():
    text = await generate_daily_questions_review(None, owner_id=1)
    assert text is None


# ===== RPT-1: Visit + Conversion Metrics =====

async def test_report_includes_visit_metrics():
    """RPT-1: Report includes visited_clients, booked_clients, visited_not_booked, conversion_rate."""
    visit_metrics = {
        "per_bot": [
            {"bot_id": "frizer-1", "visited_clients": 35, "booked_clients": 24, "visited_not_booked": 11}
        ],
        "totals": {"bots": 1, "visited_clients": 35, "booked_clients": 24, "visited_not_booked": 11},
    }
    # 11 scalars: new_bookings, cancellations, completed, no_shows, total_spent, new_clients, unmet, features, (visit_metrics not called via scalar)
    # Actually visit_metrics is called via compute_visit_metrics which uses session.execute, not scalar
    scalars = [5, 2, 3, 1, 150.0, 2, 1, 1]
    sm = await _make_sm_with_visit_metrics(
        scalars,
        [
            MagicMock(client_name="Marko", total_visits=5, total_spent=75.0),
            MagicMock(client_name="Ana", total_visits=3, total_spent=45.0),
        ],
        visit_metrics=visit_metrics,
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert isinstance(result, ReportData)

    # RPT-1: New fields in ReportData
    assert result.visited_clients == 35
    assert result.booked_clients == 24
    assert result.visited_not_booked == 11
    assert abs(result.conversion_rate - 68.57) < 0.1  # 24/35 * 100

    # RPT-1: Text output includes conversion section
    assert "📈 Konverzija:" in result.text
    assert "Posetio bota: 35" in result.text
    assert "Zakazao termin: 24" in result.text
    assert "Nije zakazao: 11" in result.text
    assert "Konverzija:" in result.text and "68" in result.text


async def test_report_conversion_rate_zero_when_no_visits():
    """RPT-1: conversion_rate = 0 when visited_clients = 0 (division by zero guard)."""
    visit_metrics = {
        "per_bot": [],
        "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
    }
    scalars = [5, 2, 3, 1, 150.0, 2, 1, 1]
    sm = await _make_sm_with_visit_metrics(
        scalars,
        [MagicMock(client_name="Marko", total_visits=5, total_spent=75.0)],
        visit_metrics=visit_metrics,
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert result.visited_clients == 0
    assert result.booked_clients == 0
    assert result.conversion_rate == 0.0
    assert "Konverzija: 0.0%" in result.text or "Konverzija: 0%" in result.text


# ===== RPT-2: Three Appointment Lines =====

async def test_report_three_appointment_lines():
    """RPT-2: Three explicit lines - new bookings, scheduled today confirmed, total for today."""
    visit_metrics = {
        "per_bot": [],
        "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
    }
    # Scalars order: new_bookings, cancellations, completed, no_shows, total_spent, new_clients, unmet, features
    # plus: scheduled_today_confirmed, total_appointments_for_today
    scalars = [5, 2, 3, 1, 150.0, 2, 1, 1, 3, 7]
    sm = await _make_sm_with_visit_metrics(
        scalars,
        [MagicMock(client_name="Marko", total_visits=5, total_spent=75.0)],
        visit_metrics=visit_metrics,
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert isinstance(result, ReportData)

    # RPT-2: New fields in ReportData
    assert result.scheduled_today_confirmed == 3
    assert result.total_appointments_for_today == 7
    assert result.total_appointments == 5  # backward compat: new_bookings

    # RPT-2: Three explicit lines in text
    assert "Novih termina (kreirani danas, confirmed): 5" in result.text
    assert "Zakazano danas (confirmed): 3" in result.text
    assert "Ukupno termini za danas (svi statusi): 7" in result.text


# ===== RPT-8: Quick Wins (Derived Rates) =====

async def test_report_no_show_rate():
    """RPT-8: no_show_rate = no_shows / (completed + no_shows) * 100."""
    visit_metrics = {
        "per_bot": [],
        "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
    }
    # completed=10, no_shows=2 -> attended=12, no_show_rate=2/12*100=16.67%
    scalars = [5, 2, 10, 2, 150.0, 2, 1, 1, 3, 7]
    sm = await _make_sm_with_visit_metrics(
        scalars,
        [MagicMock(client_name="Marko", total_visits=5, total_spent=75.0)],
        visit_metrics=visit_metrics,
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert abs(result.no_show_rate - 16.67) < 0.1
    assert "Nedolazaka (no-show):" in result.text
    assert "16.7%" in result.text or "16.6%" in result.text


async def test_report_no_show_rate_zero_when_no_attended():
    """RPT-8: no_show_rate = 0 when completed + no_shows = 0."""
    visit_metrics = {
        "per_bot": [],
        "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
    }
    scalars = [5, 2, 0, 0, 150.0, 2, 1, 1, 3, 7]
    sm = await _make_sm_with_visit_metrics(
        scalars,
        [MagicMock(client_name="Marko", total_visits=5, total_spent=75.0)],
        visit_metrics=visit_metrics,
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert result.no_show_rate == 0.0
    assert "Nedolazaka (no-show): 0.0%" in result.text or "Nedolazaka (no-show): 0%" in result.text


async def test_report_cancellation_rate():
    """RPT-8: cancellation_rate = cancellations / (new_bookings + cancellations) * 100."""
    visit_metrics = {
        "per_bot": [],
        "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
    }
    # new_bookings=5, cancellations=2 -> total_created=7, cancellation_rate=2/7*100=28.57%
    scalars = [5, 2, 10, 2, 150.0, 2, 1, 1, 3, 7]
    sm = await _make_sm_with_visit_metrics(
        scalars,
        [MagicMock(client_name="Marko", total_visits=5, total_spent=75.0)],
        visit_metrics=visit_metrics,
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert abs(result.cancellation_rate - 28.57) < 0.1
    assert "Otkazivanja:" in result.text
    assert "28.6%" in result.text or "28.5%" in result.text


async def test_report_cancellation_rate_zero_when_no_created():
    """RPT-8: cancellation_rate = 0 when new_bookings + cancellations = 0."""
    visit_metrics = {
        "per_bot": [],
        "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
    }
    scalars = [0, 0, 10, 2, 150.0, 2, 1, 1, 3, 7]
    sm = await _make_sm_with_visit_metrics(
        scalars,
        [MagicMock(client_name="Marko", total_visits=5, total_spent=75.0)],
        visit_metrics=visit_metrics,
    )

    result = await generate_daily_report(sm, owner_id=1)
    assert result.cancellation_rate == 0.0
    assert "Otkazivanja: 0.0%" in result.text or "Otkazivanja: 0%" in result.text
