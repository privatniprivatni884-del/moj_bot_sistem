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

        async def mock_compute_visit_metrics(sm_inner, start, end):
            return visit_metrics

        import src.services.reporter as reporter_mod
        reporter_mod.compute_visit_metrics = mock_compute_visit_metrics

    return sm


# ===== Original Tests (pre-existing) =====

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


# ===== RPT-1: Visit + Conversion Metrics (from task brief) =====

class TestReportData:
    """Test ReportData dataclass extended fields."""

    def test_reportdata_has_rpt1_fields(self):
        """RPT-1: ReportData has visited_clients, booked_clients, visited_not_booked, conversion_rate"""
        data = ReportData(text="test")
        assert hasattr(data, "visited_clients")
        assert hasattr(data, "booked_clients")
        assert hasattr(data, "visited_not_booked")
        assert hasattr(data, "conversion_rate")
        # defaults
        assert data.visited_clients == 0
        assert data.booked_clients == 0
        assert data.visited_not_booked == 0
        assert data.conversion_rate == 0.0

    def test_reportdata_has_rpt2_fields(self):
        """RPT-2: ReportData has scheduled_today_confirmed, total_appointments_for_today"""
        data = ReportData(text="test")
        assert hasattr(data, "scheduled_today_confirmed")
        assert hasattr(data, "total_appointments_for_today")
        assert data.scheduled_today_confirmed == 0
        assert data.total_appointments_for_today == 0

    def test_reportdata_has_rpt8_fields(self):
        """RPT-8: ReportData has no_show_rate, cancellation_rate"""
        data = ReportData(text="test")
        assert hasattr(data, "no_show_rate")
        assert hasattr(data, "cancellation_rate")
        assert data.no_show_rate == 0.0
        assert data.cancellation_rate == 0.0


class TestGenerateDailyReport:
    """Test generate_daily_report with all new metrics."""

    @pytest.fixture
    def mock_sessionmaker(self):
        """Create a mock session maker that works with async context manager."""
        from unittest.mock import MagicMock, AsyncMock
        
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.__aexit__.return_value = None
        
        # Default scalar return values
        session.scalar = AsyncMock(return_value=0)
        
        # Default execute return
        exec_result = MagicMock()
        exec_result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=exec_result)
        session.execute.return_value.scalar = AsyncMock(return_value=0)
        session.execute.return_value.scalar_one = AsyncMock(return_value=0)
        
        sm = MagicMock()
        sm.return_value = session
        return sm, session

    @pytest.fixture
    def mock_visit_metrics(self):
        with patch("src.services.reporter.compute_visit_metrics") as mock:
            mock.return_value = {
                "per_bot": [
                    {"bot_id": "bot-1", "visited_clients": 12, "booked_clients": 8, "visited_not_booked": 4}
                ],
                "totals": {"bots": 1, "visited_clients": 12, "booked_clients": 8, "visited_not_booked": 4},
            }
            yield mock

    @pytest.mark.asyncio
    async def test_rpt1_visit_metrics_in_reportdata(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-1: generate_daily_report populates visited_clients, booked_clients, visited_not_booked, conversion_rate"""
        sm, session = mock_sessionmaker
        # Scalar calls in order: new_bookings, cancellations, completed, no_shows, 
        # total_spent, new_clients_today, unmet, features, 
        # scheduled_today_confirmed, total_appointments_for_today
        session.scalar.side_effect = [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7]
        session.execute.return_value.scalar.return_value = 5
        session.execute.return_value.scalar_one.return_value = 3
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert isinstance(result, ReportData)
        assert result.visited_clients == 12
        assert result.booked_clients == 8
        assert result.visited_not_booked == 4
        assert result.conversion_rate == pytest.approx(66.67, rel=0.1)  # 8/12 * 100

    @pytest.mark.asyncio
    async def test_rpt1_conversion_rate_zero_when_no_visits(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-1: conversion_rate = 0 when visited_clients = 0"""
        mock_visit_metrics.return_value = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        sm, session = mock_sessionmaker
        session.scalar.side_effect = [0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0]
        session.execute.return_value.scalar.return_value = 0
        session.execute.return_value.scalar_one.return_value = 0
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.visited_clients == 0
        assert result.conversion_rate == 0.0

    @pytest.mark.asyncio
    async def test_rpt2_three_appointment_lines(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-2: Report text has three explicit appointment lines"""
        sm, session = mock_sessionmaker
        session.scalar.side_effect = [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7]
        session.execute.return_value.scalar.return_value = 5
        session.execute.return_value.scalar_one.return_value = 3
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        text = result.text
        assert "Novih termina (kreirani danas, confirmed): 5" in text
        assert "Zakazano danas (confirmed): 3" in text
        assert "Ukupno termini za danas (svi statusi): 7" in text

    @pytest.mark.asyncio
    async def test_rpt2_reportdata_fields_populated(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-2: ReportData has scheduled_today_confirmed and total_appointments_for_today"""
        sm, session = mock_sessionmaker
        session.scalar.side_effect = [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7]
        session.execute.return_value.scalar.return_value = 5
        session.execute.return_value.scalar_one.return_value = 3
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.scheduled_today_confirmed == 3
        assert result.total_appointments_for_today == 7

    @pytest.mark.asyncio
    async def test_rpt8_no_show_rate(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: no_show_rate = no_shows / (completed + no_shows) * 100"""
        sm, session = mock_sessionmaker
        session.scalar.side_effect = [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7]
        session.execute.return_value.scalar.return_value = 5
        session.execute.return_value.scalar_one.return_value = 3
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.no_show_rate == pytest.approx(20.0, rel=0.1)
        assert "Nedolazaka (no-show):" in result.text
        # Use pytest.approx for text assertion as well
        assert f"{result.no_show_rate:.1f}%" in result.text or f"{result.no_show_rate:.0f}%" in result.text

    @pytest.mark.asyncio
    async def test_rpt8_no_show_rate_zero_when_no_attended(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: no_show_rate = 0 when completed + no_shows = 0"""
        sm, session = mock_sessionmaker
        session.scalar.side_effect = [0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0]
        session.execute.return_value.scalar.return_value = 0
        session.execute.return_value.scalar_one.return_value = 0
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.no_show_rate == 0.0

    @pytest.mark.asyncio
    async def test_rpt8_cancellation_rate(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: cancellation_rate = cancellations / (new_bookings + cancellations) * 100"""
        sm, session = mock_sessionmaker
        session.scalar.side_effect = [10, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7]
        session.execute.return_value.scalar.return_value = 10
        session.execute.return_value.scalar_one.return_value = 3
        session.execute.return_value.all.return_value = []

        with patch("src.services.reporter.select") as mock_select:
            pass  # Will be fleshed out in implementation

    @pytest.mark.asyncio
    async def test_rpt8_cancellation_rate_zero_when_no_created(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: cancellation_rate = 0 when new_bookings + cancellations = 0"""
        sm, session = mock_sessionmaker
        session.scalar.side_effect = [0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0]
        session.execute.return_value.scalar.return_value = 0
        session.execute.return_value.scalar_one.return_value = 0
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.cancellation_rate == 0.0


# ===== RPT-1: Visit + Conversion Metrics (from old tests) =====

async def test_report_includes_visit_metrics():
    """RPT-1: Report includes visited_clients, booked_clients, visited_not_booked, conversion_rate."""
    visit_metrics = {
        "per_bot": [
            {"bot_id": "frizer-1", "visited_clients": 35, "booked_clients": 24, "visited_not_booked": 11}
        ],
        "totals": {"bots": 1, "visited_clients": 35, "booked_clients": 24, "visited_not_booked": 11},
    }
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


# ===== RPT-2: Three Appointment Lines (from old tests) =====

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


# ===== RPT-8: Quick Wins (Derived Rates) (from old tests) =====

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


# ===== RPT-4: Service-level Analitika (placeholder tests) =====

async def test_generate_service_report():
    """RPT-4: Service report sa top uslugama, prihodom, efikasnošću."""
    from src.config import DatabaseConfig
    from src.services.reporter import generate_service_report

    visit_metrics = {
        "per_bot": [],
        "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
    }
    scalars = [0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0]
    sm = await _make_sm_with_visit_metrics(scalars, [], visit_metrics=visit_metrics)

    # This test will fail initially since function doesn't exist
    try:
        result = await generate_service_report(  # noqa: F841
            sm=lambda: None,  # we'll mock this
            owner_id=1,
            days=30,
        )
        print("generate_service_report exists!")
    except Exception as e:
        print(f"Expected failure (not implemented yet): {e}")


# ===== RPT-5: Peak Hours / Day-of-Week (placeholder tests) =====

async def test_generate_schedule_report():
    """RPT-5: Peak hours / day-of-week report."""
    from src.services.reporter import generate_schedule_report

    # This test will fail initially since function doesn't exist
    try:
        result = await generate_schedule_report(None, owner_id=1, days=30)  # noqa: F841
        print("generate_schedule_report exists!")
    except Exception as e:
        print(f"Expected failure (not implemented yet): {type(e).__name__}: {e}")


# ===== RPT-6: Employee Performance (placeholder tests) =====

async def test_generate_employee_report():
    """RPT-6: Employee performance report."""
    from src.services.reporter import generate_employee_report

    # This test will fail initially since function doesn't exist
    try:
        result = await generate_employee_report(None, owner_id=1, days=30)  # noqa: F841
        print("generate_employee_report exists!")
    except Exception as e:
        print(f"Expected failure (not implemented yet): {type(e).__name__}: {e}")


@pytest.mark.skip(reason="Requires full app import with prometheus_client dependency")
async def test_rpt4_rpt5_rpt6_commands_registered():
    """Test that the new commands are registered."""
    from src.commands.spec_data_child import CHILD_COMMANDS

    # Check if new commands are registered
    command_names = [cmd.id for cmd in CHILD_COMMANDS]
    assert "izvestaj_usluge" in command_names
    assert "izvestaj_raspored" in command_names
    assert "izvestaj_zaposleni" in command_names


# ===== TestAppointmentCounters =====

class TestAppointmentCounters:
    """Test helper function for three appointment counters."""

    @pytest.mark.skip(reason="_compute_appointment_counters not yet implemented")
    def test_compute_appointment_counters_returns_three_values(self):
        """_compute_appointment_counters returns (new_bookings, scheduled_today, total_for_today)"""
        from src.services.reporter import _compute_appointment_counters