from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.father.reporting_models import MonthlyReport
from src.services.monthly_metrics import compute_monthly_metrics
from src.services.monthly_report import (
    _aggregate_and_save,
    _format_report,
)


def _make_monthly_sm(scalars: list):
    """Create mock session maker for monthly tests."""
    session = AsyncMock()
    session.scalar = AsyncMock(side_effect=scalars)
    session.__aenter__.return_value = session
    sm = MagicMock()
    sm.return_value = session
    return sm


class TestMonthlyReportModel:
    """Test MonthlyReport model has new fields."""

    def test_monthlyreport_has_visited_clients(self):
        """RPT-3: MonthlyReport model has visited_clients field"""
        report = MonthlyReport(bot_id="bot-1", month="2026-09")
        assert hasattr(report, "visited_clients")
        assert report.visited_clients == 0  # default

    def test_monthlyreport_has_conversion_rate(self):
        """RPT-3: MonthlyReport model has conversion_rate field"""
        report = MonthlyReport(bot_id="bot-1", month="2026-09")
        assert hasattr(report, "conversion_rate")
        assert report.conversion_rate is None  # nullable


class TestComputeMonthlyMetrics:
    """Test compute_monthly_metrics returns visit metrics."""

    @pytest.mark.asyncio
    async def test_compute_monthly_metrics_returns_visited_clients(self):
        """RPT-3: compute_monthly_metrics returns visited_clients and booked_clients from visit_metrics"""
        sm = _make_monthly_sm([10])

        with patch("src.services.monthly_metrics.aggregate_visit_metrics") as mock_agg:
            mock_agg.return_value = {
                "per_bot": [
                    {"bot_id": "bot-1", "visited_clients": 35, "booked_clients": 24, "visited_not_booked": 11}
                ],
                "totals": {"bots": 1, "visited_clients": 35, "booked_clients": 24, "visited_not_booked": 11},
            }
            with patch("src.services.monthly_metrics.aggregate_client_metrics") as mock_client:
                mock_client.return_value = {
                    "per_bot": [
                        {"bot_id": "bot-1", "clients_with_bookings": 20, "clients_with_cancellations": 2, "cancellation_rate": 9.0}
                    ],
                    "totals": {"bots": 1, "clients_with_bookings": 20, "clients_with_cancellations": 2, "cancellation_rate": 9.0},
                }

                result = await compute_monthly_metrics(sm, "bot-1", date(2026, 9, 1), date(2026, 9, 30))

        assert "visited_clients" in result
        assert "booked_clients" in result
        assert result["visited_clients"] == 35
        assert result["booked_clients"] == 24
        assert result["visited_not_booked"] == 11


class TestAggregateAndSave:
    """Test _aggregate_and_save populates new fields."""

    @pytest.mark.asyncio
    async def test_aggregate_and_save_populates_visited_clients_and_conversion(self):
        """RPT-3: _aggregate_and_save saves visited_clients and conversion_rate"""
        db_cfg = MagicMock()
        bot = MagicMock()
        bot.bot_id = "bot-1"
        bot.owner_telegram_id = 123

        _make_monthly_sm([50, 10000.0, 10])  # total, revenue, new_clients

        with patch("src.services.monthly_report.compute_monthly_metrics") as mock_metrics:
            mock_metrics.return_value = {
                "questions_total": 100,
                "questions_answered": 80,
                "clients_with_bookings": 30,
                "clients_with_cancellations": 3,
                "cancellation_rate": 0.09,
                "visited_not_booked": 11,
                "visited_clients": 35,
                "booked_clients": 24,
            }

            report = await _aggregate_and_save(db_cfg, bot, 2026, 9)

        assert report is not None
        assert report.visited_clients == 35
        assert report.conversion_rate == pytest.approx(68.6, rel=0.1)

    @pytest.mark.asyncio
    async def test_aggregate_and_save_conversion_none_when_zero_visits(self):
        """RPT-3: conversion_rate = None when visited_clients = 0"""
        db_cfg = MagicMock()
        bot = MagicMock()
        bot.bot_id = "bot-1"

        _make_monthly_sm([0, 0.0, 0])

        with patch("src.services.monthly_report.compute_monthly_metrics") as mock_metrics:
            mock_metrics.return_value = {
                "questions_total": 0,
                "questions_answered": 0,
                "clients_with_bookings": 0,
                "clients_with_cancellations": 0,
                "cancellation_rate": None,
                "visited_not_booked": 0,
                "visited_clients": 0,
                "booked_clients": 0,
            }

            report = await _aggregate_and_save(db_cfg, bot, 2026, 9)

        assert report.visited_clients == 0
        assert report.conversion_rate is None


class TestFormatReport:
    """Test _format_report includes conversion line."""

    def test_format_report_includes_conversion_line(self):
        """RPT-3: _format_report shows 'Konverzija poseta: XX.X%'"""
        report = MonthlyReport(
            bot_id="bot-1",
            month="2026-09",
            total_appointments=50,
            total_revenue=10000.0,
            new_clients=10,
            returning_clients=40,
            questions_total=100,
            questions_answered=80,
            clients_with_bookings=30,
            clients_with_cancellations=3,
            cancellation_rate=0.09,
            visited_not_booked=11,
            visited_clients=35,
            conversion_rate=68.6,
        )

        text = _format_report(report, "Test Salon")

        assert "Posetilo bota: 35" in text
        assert "Konverzija poseta: 68.6%" in text

    def test_format_report_handles_none_conversion(self):
        """RPT-3: _format_report handles conversion_rate = None"""
        report = MonthlyReport(
            bot_id="bot-1",
            month="2026-09",
            total_appointments=0,
            total_revenue=0.0,
            new_clients=0,
            returning_clients=0,
            questions_total=0,
            questions_answered=0,
            clients_with_bookings=0,
            clients_with_cancellations=0,
            cancellation_rate=None,
            visited_not_booked=0,
            visited_clients=0,
            conversion_rate=None,
        )

        text = _format_report(report, "Test Salon")

        assert "Posetilo bota: 0" in text
        assert "Konverzija poseta: —" in text or "Konverzija poseta: 0.0%" in text
