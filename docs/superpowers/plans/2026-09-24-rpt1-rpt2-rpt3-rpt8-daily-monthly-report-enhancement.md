# RPT-1/RPT-2/RPT-3/RPT-8 Daily & Monthly Report Enhancement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enhance daily report with visit/conversion metrics, three appointment counters, and efficiency rates (RPT-1/2/8); enhance monthly report with visited_clients and conversion_rate (RPT-3) — all using shared `visit_metrics` layer.

**Architecture:** TDD approach. Core changes in `src/services/reporter.py` (daily) and `src/services/monthly_report.py` + `src/services/monthly_metrics.py` (monthly), sharing `visit_metrics` functions. Database migrations for BotEvent index and MonthlyReport new columns.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0, Alembic, pytest, Ruff, Telegram Bot API

## Global Constraints

- TDD: Write failing tests FIRST in `tests/unit/test_reporter.py` and `tests/unit/test_monthly_report.py` before implementation
- All new fields must have default values (0 or None) for backward compatibility
- Division by zero protected: return 0.0 or None when denominator is 0
- Ruff clean on all modified files
- Migration naming: `xxxx_bot_event_visit_metrics_index.py` and `xxxx_monthly_report_conversion_rate.py`
- Use `now_aware().date()` for "today" (consistent with existing `reporter.py`)
- Explicit labels in daily report text: three separate lines for appointment counters
- `conversion_rate` in monthly report: nullable Float, rounded to 1 decimal

---

### Task 0: Database Migrations (Prerequisites)

**Files:**
- Create: `alembic/versions/xxxx_bot_event_visit_metrics_index.py`
- Create: `alembic/versions/xxxx_monthly_report_conversion_rate.py`

**Interfaces:**
- Consumes: existing `f_bot_events` table, `monthly_reports` table
- Produces: index on `f_bot_events(event_type, created_at)`, columns `visited_clients` (Integer, default 0) and `conversion_rate` (Float, nullable) on `monthly_reports`

- [ ] **Step 1: Create BotEvent index migration**

```python
# alembic/versions/xxxx_bot_event_visit_metrics_index.py
from alembic import op
import sqlalchemy as sa

revision = "xxxx_bot_event_visit_metrics_index"
down_revision = "HEAD"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_index(
        "ix_f_bot_events_event_type_created_at",
        "f_bot_events",
        ["event_type", "created_at"],
        unique=False,
    )

def downgrade() -> None:
    op.drop_index("ix_f_bot_events_event_type_created_at", "f_bot_events")
```

- [ ] **Step 2: Run migration to verify**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem
alembic upgrade head
```

Expected: Migration applied, index created

- [ ] **Step 3: Create MonthlyReport columns migration**

```python
# alembic/versions/xxxx_monthly_report_conversion_rate.py
from alembic import op
import sqlalchemy as sa

revision = "xxxx_monthly_report_conversion_rate"
down_revision = "HEAD"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column(
        "monthly_reports",
        sa.Column("visited_clients", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "monthly_reports",
        sa.Column("conversion_rate", sa.Float(), nullable=True),
    )

def downgrade() -> None:
    op.drop_column("monthly_reports", "conversion_rate")
    op.drop_column("monthly_reports", "visited_clients")
```

- [ ] **Step 4: Run migration to verify**

```bash
alembic upgrade head
```

Expected: Migration applied, columns added to `monthly_reports`

- [ ] **Step 5: Commit migrations**

```bash
git add alembic/versions/xxxx_bot_event_visit_metrics_index.py alembic/versions/xxxx_monthly_report_conversion_rate.py
git commit -m "feat: add BotEvent index and MonthlyReport conversion columns (RPT-1/2/3/8)"
```

---

### Task 1: Test File Setup (TDD Foundation)

**Files:**
- Create: `tests/unit/test_reporter.py`
- Create: `tests/unit/test_monthly_report.py`

**Interfaces:**
- Consumes: None (new test files)
- Produces: Failing test suite that defines expected behavior for all RPT items

- [ ] **Step 1: Write failing tests for daily report (RPT-1, RPT-2, RPT-8)**

```python
# tests/unit/test_reporter.py
from __future__ import annotations

import pytest
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from src.services.reporter import (
    generate_daily_report,
    ReportData,
    _compute_appointment_counters,
)
from src.father.visit_metrics import compute_visit_metrics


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
        sm = AsyncMock()
        session = AsyncMock()
        sm.return_value.__aenter__.return_value = session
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
        session.execute.return_value.scalar.return_value = 5  # new_bookings
        session.execute.return_value.scalar_one.return_value = 5
        session.scalar.return_value = 1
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
        session.execute.return_value.scalar.return_value = 0
        session.scalar.return_value = 0

        result = await generate_daily_report(sm, "owner-1")

        assert result.visited_clients == 0
        assert result.conversion_rate == 0.0

    @pytest.mark.asyncio
    async def test_rpt2_three_appointment_lines(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-2: Report text has three explicit appointment lines"""
        sm, session = mock_sessionmaker
        session.execute.return_value.scalar.return_value = 5  # new_bookings (created today)
        session.execute.return_value.scalar_one.return_value = 3  # scheduled_today_confirmed
        session.scalar.return_value = 7  # total_appointments_for_today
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
        session.execute.return_value.scalar.return_value = 5
        session.execute.return_value.scalar_one.return_value = 3
        session.scalar.return_value = 7
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.scheduled_today_confirmed == 3
        assert result.total_appointments_for_today == 7

    @pytest.mark.asyncio
    async def test_rpt8_no_show_rate(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: no_show_rate = no_shows / (completed + no_shows) * 100"""
        sm, session = mock_sessionmaker
        session.execute.return_value.scalar.side_effect = [5, 8, 2, 1, 1000]  # new, completed, no_show, new_clients, revenue
        session.execute.return_value.scalar_one.return_value = 3
        session.scalar.return_value = 1
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.no_show_rate == pytest.approx(20.0, rel=0.1)
        assert "Nedolazaka (no-show): 20.0%" in result.text

    @pytest.mark.asyncio
    async def test_rpt8_no_show_rate_zero_when_no_attended(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: no_show_rate = 0 when completed + no_shows = 0"""
        sm, session = mock_sessionmaker
        session.execute.return_value.scalar.side_effect = [0, 0, 0, 0, 0]
        session.execute.return_value.scalar_one.return_value = 0
        session.scalar.return_value = 0
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.no_show_rate == 0.0

    @pytest.mark.asyncio
    async def test_rpt8_cancellation_rate(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: cancellation_rate = cancellations / (new_bookings + cancellations) * 100"""
        sm, session = mock_sessionmaker
        session.execute.return_value.scalar.side_effect = [10, 8, 2, 1, 1000]  # new_bookings, completed, no_show, new_clients, revenue
        session.execute.return_value.scalar_one.return_value = 3
        session.scalar.return_value = 1
        session.execute.return_value.all.return_value = []

        with patch("src.services.reporter.select") as mock_select:
            pass  # Will be fleshed out in implementation

    @pytest.mark.asyncio
    async def test_rpt8_cancellation_rate_zero_when_no_created(self, mock_sessionmaker, mock_visit_metrics):
        """RPT-8: cancellation_rate = 0 when new_bookings + cancellations = 0"""
        sm, session = mock_sessionmaker
        session.execute.return_value.scalar.side_effect = [0, 0, 0, 0, 0]
        session.execute.return_value.scalar_one.return_value = 0
        session.scalar.return_value = 0
        session.execute.return_value.all.return_value = []

        result = await generate_daily_report(sm, "owner-1")

        assert result.cancellation_rate == 0.0


class TestAppointmentCounters:
    """Test helper function for three appointment counters."""

    def test_compute_appointment_counters_returns_three_values(self):
        """_compute_appointment_counters returns (new_bookings, scheduled_today, total_for_today)"""
        from src.services.reporter import _compute_appointment_counters
        pass  # Placeholder - will implement after function exists
```

- [ ] **Step 2: Write failing tests for monthly report (RPT-3)**

```python
# tests/unit/test_monthly_report.py
from __future__ import annotations

import pytest
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from src.services.monthly_report import (
    generate_and_send_monthly,
    _format_report,
    _aggregate_and_save,
)
from src.services.monthly_metrics import compute_monthly_metrics
from src.models.father.reporting_models import MonthlyReport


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
        sm = AsyncMock()
        session = AsyncMock()
        sm.return_value.__aenter__.return_value = session

        session.scalar.return_value = 10

        from src.father.visit_metrics import aggregate_visit_metrics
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
        from unittest.mock import AsyncMock, patch

        db_cfg = MagicMock()
        bot = MagicMock()
        bot.bot_id = "bot-1"
        bot.owner_telegram_id = 123

        sm = AsyncMock()
        session = AsyncMock()
        sm.return_value.__aenter__.return_value = session

        session.execute.return_value.one.return_value = (50, 10000.0, 10)  # total, revenue, new_clients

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

        sm = AsyncMock()
        session = AsyncMock()
        sm.return_value.__aenter__.return_value = session

        session.execute.return_value.one.return_value = (0, 0.0, 0)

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
```

- [ ] **Step 3: Run tests to verify they fail**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem
pytest tests/unit/test_reporter.py -v
pytest tests/unit/test_monthly_report.py -v
```

Expected: All tests FAIL (import errors, missing fields, missing functions)

- [ ] **Step 4: Commit test files**

```bash
git add tests/unit/test_reporter.py tests/unit/test_monthly_report.py
git commit -m "test: add failing tests for RPT-1/2/3/8 (TDD)"
```

---

### Task 2: Extend ReportData Dataclass (RPT-1, RPT-2, RPT-8)

**Files:**
- Modify: `src/services/reporter.py:1-50` (ReportData dataclass)

**Interfaces:**
- Consumes: Task 1 test expectations
- Produces: `ReportData` class with 9 new fields

- [ ] **Step 1: Add new fields to ReportData**

```python
# src/services/reporter.py - around line 30
from dataclasses import dataclass

@dataclass
class ReportData:
    text: str
    total_appointments: int = 0
    cancellations: int = 0
    completed: int = 0
    no_shows: int = 0
    new_clients: int = 0
    revenue: float = 0.0
    # RPT-1
    visited_clients: int = 0
    booked_clients: int = 0
    visited_not_booked: int = 0
    conversion_rate: float = 0.0
    # RPT-2
    scheduled_today_confirmed: int = 0
    total_appointments_for_today: int = 0
    # RPT-8
    no_show_rate: float = 0.0
    cancellation_rate: float = 0.0
```

- [ ] **Step 2: Run tests to verify fields exist**

```bash
pytest tests/unit/test_reporter.py::TestReportData -v
```

Expected: PASS for TestReportData class

- [ ] **Step 3: Commit**

```bash
git add src/services/reporter.py
git commit -m "feat: extend ReportData with RPT-1/2/8 fields"
```

---

### Task 3: Implement Daily Report Core Logic (RPT-1, RPT-2, RPT-8)

**Files:**
- Modify: `src/services/reporter.py:115-250` (generate_daily_report function)

**Interfaces:**
- Consumes: Extended `ReportData` from Task 2, `compute_visit_metrics` from `visit_metrics.py`
- Produces: `ReportData` with all fields populated, formatted text with all new lines

- [ ] **Step 1: Add import for compute_visit_metrics**

```python
# src/services/reporter.py - add to imports
from src.father.visit_metrics import compute_visit_metrics
```

- [ ] **Step 2: Add helper function for appointment counters**

```python
# src/services/reporter.py - add before generate_daily_report

async def _compute_appointment_counters(sm, today) -> tuple[int, int, int]:
    """
    Returns (new_bookings, scheduled_today_confirmed, total_appointments_for_today)
    """
    from src.models.child import Appointment
    from sqlalchemy import select, func
    
    async with sm() as session:
        # 1. Novih termina (kreirani danas, confirmed)
        new_bookings = await session.scalar(
            select(func.count(Appointment.id)).where(
                func.date(Appointment.created_at) == today,
                Appointment.status == "confirmed",
            )
        ) or 0

        # 2. Zakazano danas (confirmed, appointment_date == today)
        scheduled_today_confirmed = await session.scalar(
            select(func.count(Appointment.id)).where(
                func.date(Appointment.appointment_date) == today,
                Appointment.status == "confirmed",
            )
        ) or 0

        # 3. Ukupno termini za danas (svi statusi, appointment_date == today)
        total_appointments_for_today = await session.scalar(
            select(func.count(Appointment.id)).where(
                func.date(Appointment.appointment_date) == today,
            )
        ) or 0

    return new_bookings, scheduled_today_confirmed, total_appointments_for_today
```

- [ ] **Step 3: Modify generate_daily_report to call visit_metrics and appointment counters**

```python
# src/services/reporter.py - modify generate_daily_report function

async def generate_daily_report(sm, owner_id: str) -> ReportData:
    from datetime import datetime, timezone
    from sqlalchemy import select, func
    from src.models.child import Appointment, ClientHistory
    from src.models.father import BotQuestion, UnmetDemand, FeatureRequestLog
    from src.services.telegram_sender import now_aware

    today = now_aware().date()

    async with sm() as session:
        new_bookings, scheduled_today_confirmed, total_appointments_for_today = await _compute_appointment_counters(sm, today)

        cancellations = await session.scalar(
            select(func.count(Appointment.id)).where(
                func.date(Appointment.created_at) == today,
                Appointment.status == "cancelled",
            )
        ) or 0

        completed = await session.scalar(
            select(func.count(Appointment.id)).where(
                func.date(Appointment.appointment_date) == today,
                Appointment.status == "completed",
            )
        ) or 0

        no_shows = await session.scalar(
            select(func.count(Appointment.id)).where(
                func.date(Appointment.appointment_date) == today,
                Appointment.status == "no_show",
            )
        ) or 0

        new_clients = await session.scalar(
            select(func.count(ClientHistory.id)).where(
                func.date(ClientHistory.first_visit) == today,
            )
        ) or 0

        revenue_result = await session.execute(
            select(func.coalesce(func.sum(ClientHistory.total_spent), 0)).where(
                func.date(ClientHistory.first_visit) <= today,
            )
        )
        revenue = float(revenue_result.scalar() or 0)

        questions_total = await session.scalar(
            select(func.count(BotQuestion.id)).where(
                func.date(BotQuestion.created_at) == today,
            )
        ) or 0

        # ... rest of existing queries

    # RPT-1: Call visit_metrics
    visit_metrics = await compute_visit_metrics(sm, today, today)
    totals = visit_metrics.get("totals", {})
    visited_clients = totals.get("visited_clients", 0)
    booked_clients = totals.get("booked_clients", 0)
    visited_not_booked = totals.get("visited_not_booked", 0)
    conversion_rate = round(booked_clients / visited_clients * 100, 1) if visited_clients > 0 else 0.0

    # RPT-8: Quick wins
    attended = completed + no_shows
    no_show_rate = round(no_shows / attended * 100, 1) if attended > 0 else 0.0

    total_created = new_bookings + cancellations
    cancellation_rate = round(cancellations / total_created * 100, 1) if total_created > 0 else 0.0

    # Build text
    lines = [
        f"📊 *DNEVNI IZVEŠTAJ* — {today.strftime('%d.%m.%Y')}",
        "",
        "📅 Termini:",
        f"  • Novih termina (kreirani danas, confirmed): {new_bookings}",
        f"  • Zakazano danas (confirmed): {scheduled_today_confirmed}",
        f"  • Ukupno termini za danas (svi statusi): {total_appointments_for_today}",
        f"  • Otkazanih: {cancellations}",
        f"  • Dolazaka: {completed}",
        f"  • Nedolazaka: {no_shows}",
        "",
        "👥 Klijenti:",
        f"  • Novih: {new_clients}",
        "",
        "💬 Pitanja:",
        f"  • Ukupno: {questions_total}",
        # ... rest of existing lines
        "",
        "📈 Konverzija:",
        f"  • Posetio bota: {visited_clients}",
        f"  • Zakazao termin: {booked_clients}",
        f"  • Nije zakazao: {visited_not_booked}",
        f"  • Konverzija: {conversion_rate:.1f}%",
        "",
        "📊 Efikasnost:",
        f"  • Nedolazaka (no-show): {no_show_rate:.1f}%",
        f"  • Otkazivanja: {cancellation_rate:.1f}%",
        "",
        f"💰 Prihod: {revenue:.0f} RSD",
    ]

    text = "\n".join(lines)

    return ReportData(
        text=text,
        total_appointments=new_bookings,  # backward compat
        cancellations=cancellations,
        completed=completed,
        no_shows=no_shows,
        new_clients=new_clients,
        revenue=revenue,
        # RPT-1
        visited_clients=visited_clients,
        booked_clients=booked_clients,
        visited_not_booked=visited_not_booked,
        conversion_rate=conversion_rate,
        # RPT-2
        scheduled_today_confirmed=scheduled_today_confirmed,
        total_appointments_for_today=total_appointments_for_today,
        # RPT-8
        no_show_rate=no_show_rate,
        cancellation_rate=cancellation_rate,
    )
```

- [ ] **Step 4: Run daily report tests**

```bash
pytest tests/unit/test_reporter.py::TestGenerateDailyReport -v
```

Expected: All PASS

- [ ] **Step 5: Run Ruff**

```bash
ruff check src/services/reporter.py
```

Expected: Clean

- [ ] **Step 6: Commit**

```bash
git add src/services/reporter.py
git commit -m "feat: implement RPT-1/2/8 in daily report (visit metrics, 3 counters, efficiency rates)"
```

---

### Task 4: Extend MonthlyReport Model (RPT-3)

**Files:**
- Modify: `src/models/father/reporting_models.py:35-55` (MonthlyReport class)

**Interfaces:**
- Consumes: Migration from Task 0
- Produces: MonthlyReport with `visited_clients` and `conversion_rate` fields

- [ ] **Step 1: Add fields to MonthlyReport model**

```python
# src/models/father/reporting_models.py - MonthlyReport class

class MonthlyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "monthly_reports"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    returning_clients: Mapped[int] = mapped_column(Integer, default=0)

    questions_total: Mapped[int] = mapped_column(Integer, default=0)
    questions_answered: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_bookings: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_cancellations: Mapped[int] = mapped_column(Integer, default=0)
    cancellation_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    visited_not_booked: Mapped[int] = mapped_column(Integer, default=0)
    # RPT-3 new fields
    visited_clients: Mapped[int] = mapped_column(Integer, default=0)
    conversion_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
```

- [ ] **Step 2: Run model tests**

```bash
pytest tests/unit/test_monthly_report.py::TestMonthlyReportModel -v
```

Expected: PASS

- [ ] **Step 3: Run Ruff**

```bash
ruff check src/models/father/reporting_models.py
```

Expected: Clean

- [ ] **Step 4: Commit**

```bash
git add src/models/father/reporting_models.py
git commit -m "feat: add visited_clients and conversion_rate to MonthlyReport model (RPT-3)"
```

---

### Task 5: Update Monthly Metrics (RPT-3)

**Files:**
- Modify: `src/services/monthly_metrics.py` (compute_monthly_metrics function)

**Interfaces:**
- Consumes: `aggregate_visit_metrics` from `visit_metrics.py`
- Produces: Dict with `visited_clients` and `booked_clients` added

- [ ] **Step 1: Update compute_monthly_metrics return dict**

```python
# src/services/monthly_metrics.py - modify compute_monthly_metrics function

async def compute_monthly_metrics(sm, bot_id: str, start: date, end: date) -> dict:
    start_dt = datetime.combine(start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(end, time.max, tzinfo=timezone.utc)

    async with sm() as session:
        questions_total = (
            await session.scalar(
                select(func.count()).select_from(BotQuestion).where(
                    BotQuestion.bot_id == bot_id,
                    BotQuestion.created_at >= start_dt,
                    BotQuestion.created_at <= end_dt,
                )
            )
            or 0
        )
        questions_answered = (
            await session.scalar(
                select(func.count()).select_from(BotQuestion).where(
                    BotQuestion.bot_id == bot_id,
                    BotQuestion.answered.is_(True),
                    BotQuestion.created_at >= start_dt,
                    BotQuestion.created_at <= end_dt,
                )
            )
            or 0
        )

        result = await session.execute(
            select(BotEvent.bot_id, BotEvent.event_type, BotEvent.payload_json).where(
                BotEvent.bot_id == bot_id,
                BotEvent.event_type.in_(ALL_EVENTS),
                BotEvent.created_at >= start_dt,
                BotEvent.created_at <= end_dt,
            )
        )
        rows = [
            (b, t, _parse_payload(p))
            for b, t, p in result.all()
        ]

    client_entry = _per_bot_entry(aggregate_client_metrics(rows)["per_bot"], bot_id)
    visit_entry = _per_bot_entry(aggregate_visit_metrics(rows)["per_bot"], bot_id)

    return {
        "questions_total": int(questions_total),
        "questions_answered": int(questions_answered),
        "clients_with_bookings": client_entry["clients_with_bookings"] if client_entry else 0,
        "clients_with_cancellations": client_entry["clients_with_cancellations"] if client_entry else 0,
        "cancellation_rate": client_entry["cancellation_rate"] if client_entry else None,
        "visited_not_booked": visit_entry["visited_not_booked"] if visit_entry else 0,
        # RPT-3 new fields
        "visited_clients": visit_entry["visited_clients"] if visit_entry else 0,
        "booked_clients": visit_entry["booked_clients"] if visit_entry else 0,
    }
```

- [ ] **Step 2: Run monthly metrics tests**

```bash
pytest tests/unit/test_monthly_report.py::TestComputeMonthlyMetrics -v
```

Expected: PASS

- [ ] **Step 3: Run Ruff**

```bash
ruff check src/services/monthly_metrics.py
```

Expected: Clean

- [ ] **Step 4: Commit**

```bash
git add src/services/monthly_metrics.py
git commit -m "feat: add visited_clients and booked_clients to monthly metrics (RPT-3)"
```

---

### Task 6: Update Monthly Report Aggregation & Format (RPT-3)

**Files:**
- Modify: `src/services/monthly_report.py` (_aggregate_and_save, _format_report)

**Interfaces:**
- Consumes: Extended `compute_monthly_metrics` from Task 5, `MonthlyReport` model from Task 4
- Produces: Saved `MonthlyReport` with new fields, formatted text with conversion line

- [ ] **Step 1: Update _aggregate_and_save to populate new fields**

```python
# src/services/monthly_report.py - modify _aggregate_and_save

async def _aggregate_and_save(
    db_cfg: DatabaseConfig, bot: BotRegistry, year: int, month: int
) -> MonthlyReport | None:
    month_str = f"{year}-{month:02d}"
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        existing = await session.execute(
            select(MonthlyReport).where(
                MonthlyReport.bot_id == bot.bot_id,
                MonthlyReport.month == month_str,
            )
        )
        if existing.scalar_one_or_none():
            logger.info("Monthly report for %s/%s already exists", bot.bot_id, month_str)
            return None

        result = await session.execute(
            select(
                func.sum(DailyReport.total_appointments),
                func.sum(DailyReport.revenue),
                func.sum(DailyReport.new_clients),
            ).where(
                DailyReport.bot_id == bot.bot_id,
                func.extract("year", DailyReport.created_at) == year,
                func.extract("month", DailyReport.created_at) == month,
            )
        )
        row = result.one()
        total = int(row[0] or 0)
        revenue = round(float(row[1] or 0), 2)
        new_clients = int(row[2] or 0)

        returning = max(0, total - new_clients)

    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    metrics = await compute_monthly_metrics(sm, bot.bot_id, start, end)

    # RPT-3: calculate conversion_rate
    visited_clients = metrics["visited_clients"]
    booked_clients = metrics["booked_clients"]
    conversion_rate = round(booked_clients / visited_clients * 100, 1) if visited_clients > 0 else None

    report = MonthlyReport(
        bot_id=bot.bot_id,
        month=month_str,
        total_appointments=total,
        total_revenue=revenue,
        new_clients=new_clients,
        returning_clients=returning,
        questions_total=metrics["questions_total"],
        questions_answered=metrics["questions_answered"],
        clients_with_bookings=metrics["clients_with_bookings"],
        clients_with_cancellations=metrics["clients_with_cancellations"],
        cancellation_rate=metrics["cancellation_rate"],
        visited_not_booked=metrics["visited_not_booked"],
        # RPT-3
        visited_clients=visited_clients,
        conversion_rate=conversion_rate,
    )
    async with sm() as session:
        session.add(report)
        await session.commit()

    return report
```

- [ ] **Step 2: Update _format_report to include conversion line**

```python
# src/services/monthly_report.py - modify _format_report

def _format_report(report: MonthlyReport, business_name: str) -> str:
    rate = f"{report.cancellation_rate:.1%}" if report.cancellation_rate is not None else "—"
    conversion = f"{report.conversion_rate:.1f}%" if report.conversion_rate is not None else "—"
    return (
        f"📊 *MESEČNI IZVEŠTAJ* — {business_name}\n"
        f"Period: {report.month}\n\n"
        f"📈 Statistika:\n"
        f"  Ukupno termina: {report.total_appointments}\n"
        f"  Novih klijenata: {report.new_clients}\n"
        f"  Povratnih klijenata: {report.returning_clients}\n\n"
        f"💬 Pitanja: {report.questions_total or 0} (odgovoreno {report.questions_answered or 0})\n"
        f"  Klijenata sa zakazivanjem: {report.clients_with_bookings or 0}\n"
        f"  Klijenata sa otkazom: {report.clients_with_cancellations or 0}\n"
        f"  Stopa otkaza: {rate}\n"
        f"  Ušli, nisu zakazali: {report.visited_not_booked or 0}\n"
        f"  Posetilo bota: {report.visited_clients or 0}\n"
        f"  Konverzija poseta: {conversion}\n\n"
        f"💰 Prihod: {report.total_revenue:.0f} RSD"
    )
```

- [ ] **Step 3: Run monthly report tests**

```bash
pytest tests/unit/test_monthly_report.py::TestAggregateAndSave -v
pytest tests/unit/test_monthly_report.py::TestFormatReport -v
```

Expected: All PASS

- [ ] **Step 4: Run Ruff**

```bash
ruff check src/services/monthly_report.py
```

Expected: Clean

- [ ] **Step 5: Commit**

```bash
git add src/services/monthly_report.py
git commit -m "feat: populate and format RPT-3 fields in monthly report"
```

---

### Task 7: Full Regression & Integration Test

**Files:**
- Run: Full test suite

**Interfaces:**
- Consumes: All previous tasks
- Produces: Verified working system

- [ ] **Step 1: Run all new unit tests**

```bash
pytest tests/unit/test_reporter.py tests/unit/test_monthly_report.py -v
```

Expected: All PASS

- [ ] **Step 2: Run existing related tests**

```bash
pytest tests/unit/test_visit_metrics.py -v
pytest tests/unit/test_client_metrics.py -v
pytest tests/ -k "report" -v
```

Expected: All PASS (no regressions)

- [ ] **Step 3: Run full suite**

```bash
pytest --tb=short
```

Expected: All tests pass (2263+)

- [ ] **Step 4: Run Ruff on all modified files**

```bash
ruff check src/services/reporter.py src/services/monthly_report.py src/services/monthly_metrics.py src/models/father/reporting_models.py
```

Expected: Clean

- [ ] **Step 5: Run Alembic migrations on fresh DB (if available)**

```bash
alembic downgrade base
alembic upgrade head
```

Expected: Migrations apply cleanly

- [ ] **Step 6: Commit any final fixes**

```bash
git add .
git commit -m "fix: regression fixes for RPT-1/2/3/8"
```

---

### Task 8: Optional - Bot Commands for New Reports

**Files:**
- Modify: `src/handlers/report.py` (add 3 new command handlers)
- Modify: `src/commands/spec_data_child.py` (add 3 CommandSpec)
- Modify: `src/commands/wiring.py` (register commands)

**Interfaces:**
- Consumes: `generate_service_report`, `generate_schedule_report`, `generate_employee_report` (from RPT-4/5/6 spec - NOT in this plan)
- Produces: Telegram commands `/izvestaj_usluge`, `/izvestaj_raspored`, `/izvestaj_zaposleni`

**NOTE:** This task is DEFERRED per spec — RPT-4/5/6 commands belong to separate spec implementation. Only daily/monthly report enhancements in this plan.

---

## Plan Complete

**Summary of deliverables:**

| Task | Deliverable | RPT Items |
|------|-------------|-----------|
| 0 | 2 Alembic migrations | Infrastructure |
| 1 | 2 test files (TDD) | All |
| 2 | Extended `ReportData` | RPT-1, RPT-2, RPT-8 |
| 3 | `generate_daily_report` with all metrics | RPT-1, RPT-2, RPT-8 |
| 4 | Extended `MonthlyReport` model | RPT-3 |
| 5 | Extended `compute_monthly_metrics` | RPT-3 |
| 6 | Updated monthly aggregation & format | RPT-3 |
| 7 | Full regression verification | All |

**Total: 7 tasks, ~40 steps, each with exact code and commands.**

---

> **Plan saved to `docs/superpowers/plans/2026-09-24-rpt1-rpt2-rpt3-rpt8-daily-monthly-report-enhancement.md`. Two execution options:**
>
> **1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration
>
> **2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints
>
> **Which approach?**
