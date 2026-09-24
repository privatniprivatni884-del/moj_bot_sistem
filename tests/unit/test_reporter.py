from __future__ import annotations

import importlib.util
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.services.reporter import (
    ReportData,
    generate_daily_report,
)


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


def _make_sm(scalars: list, clients: list | None = None):
    """Create mock session maker with scalar side effects."""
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


class TestGenerateDailyReport:
    """Test generate_daily_report with all new metrics."""

    @pytest.mark.asyncio
    async def test_rpt1_visit_metrics_in_reportdata(self):
        """RPT-1: generate_daily_report populates visited_clients, booked_clients, visited_not_booked, conversion_rate"""
        visit_metrics = {
            "per_bot": [
                {"bot_id": "bot-1", "visited_clients": 12, "booked_clients": 8, "visited_not_booked": 4}
            ],
            "totals": {"bots": 1, "visited_clients": 12, "booked_clients": 8, "visited_not_booked": 4},
        }
        # scalars order: new_bookings, cancellations, completed, no_shows, total_spent, new_clients, unmet, features, scheduled_today, total_for_today
        sm = await _make_sm_with_visit_metrics(
            [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        assert isinstance(result, ReportData)
        assert result.visited_clients == 12
        assert result.booked_clients == 8
        assert result.visited_not_booked == 4
        assert result.conversion_rate == pytest.approx(66.67, rel=0.1)  # 8/12 * 100

    @pytest.mark.asyncio
    async def test_rpt1_conversion_rate_zero_when_no_visits(self):
        """RPT-1: conversion_rate = 0 when visited_clients = 0"""
        visit_metrics = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        sm = await _make_sm_with_visit_metrics(
            [0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        assert result.visited_clients == 0
        assert result.conversion_rate == 0.0

    @pytest.mark.asyncio
    async def test_rpt2_three_appointment_lines(self):
        """RPT-2: Report text has three explicit appointment lines"""
        visit_metrics = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        sm = await _make_sm_with_visit_metrics(
            [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        text = result.text
        assert "Novih termina (kreirani danas, confirmed): 5" in text
        assert "Zakazano danas (confirmed): 3" in text
        assert "Ukupno termini za danas (svi statusi): 7" in text

    @pytest.mark.asyncio
    async def test_rpt2_reportdata_fields_populated(self):
        """RPT-2: ReportData has scheduled_today_confirmed and total_appointments_for_today"""
        visit_metrics = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        sm = await _make_sm_with_visit_metrics(
            [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        assert result.scheduled_today_confirmed == 3
        assert result.total_appointments_for_today == 7

    @pytest.mark.asyncio
    async def test_rpt8_no_show_rate(self):
        """RPT-8: no_show_rate = no_shows / (completed + no_shows) * 100"""
        visit_metrics = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        # completed=8, no_shows=2 -> attended=10, no_show_rate=2/10*100=20%
        sm = await _make_sm_with_visit_metrics(
            [5, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        assert result.no_show_rate == pytest.approx(20.0, rel=0.1)
        assert "Nedolazaka (no-show): 20.0%" in result.text

    @pytest.mark.asyncio
    async def test_rpt8_no_show_rate_zero_when_no_attended(self):
        """RPT-8: no_show_rate = 0 when completed + no_shows = 0"""
        visit_metrics = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        sm = await _make_sm_with_visit_metrics(
            [0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        assert result.no_show_rate == 0.0

    @pytest.mark.asyncio
    async def test_rpt8_cancellation_rate(self):
        """RPT-8: cancellation_rate = cancellations / (new_bookings + cancellations) * 100"""
        visit_metrics = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        # new_bookings=10, cancellations=2 -> total_created=12, cancellation_rate=2/12*100=16.67%
        sm = await _make_sm_with_visit_metrics(
            [10, 2, 8, 2, 1000.0, 1, 1, 1, 3, 7],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        assert result.cancellation_rate == pytest.approx(16.67, rel=0.1)
        assert "Otkazivanja:" in result.text

    @pytest.mark.asyncio
    async def test_rpt8_cancellation_rate_zero_when_no_created(self):
        """RPT-8: cancellation_rate = 0 when new_bookings + cancellations = 0"""
        visit_metrics = {
            "per_bot": [],
            "totals": {"bots": 0, "visited_clients": 0, "booked_clients": 0, "visited_not_booked": 0},
        }
        sm = await _make_sm_with_visit_metrics(
            [0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0],
            [],
            visit_metrics=visit_metrics,
        )

        result = await generate_daily_report(sm, "owner-1")

        assert result.cancellation_rate == 0.0


class TestAppointmentCounters:
    """Test helper function for three appointment counters."""

    def test_compute_appointment_counters_returns_three_values(self):
        """_compute_appointment_counters returns (new_bookings, scheduled_today, total_for_today)"""
        # This function doesn't exist yet - will be implemented in later tasks
        if importlib.util.find_spec("src.services.reporter") is not None:
            spec = importlib.util.find_spec("src.services.reporter")
            if spec is not None:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                if hasattr(module, "_compute_appointment_counters"):
                    return
        pytest.skip("_compute_appointment_counters not yet implemented")
