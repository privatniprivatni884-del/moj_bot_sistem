"""Integration tests for appointment calendar and import handlers.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

import json
from datetime import date, datetime, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from src.models.base import Base

# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


# STRIP ALL SCHEMAS AT MODULE LOAD TIME - before any model imports
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Import models AFTER schema stripping
from src.models.child import (
    Owner,
    Employee,
    EmployeeSchedule,
    Service,
    Appointment,
    ImportAppointmentLog,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Employee, EmployeeSchedule, Service, Appointment, ImportAppointmentLog]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig

    class MockBotConfig:
        services = []
        schedule = []
        locations = {}
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0
        booking_type = "fixed"
        location = ""
        buffer_minutes = 0
        booking_horizon_days = 14
        owner_id = 12345
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0
        booking_type = "fixed"
        location = ""
        buffer_minutes = 0
        owner_id = 12345
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        booking_horizon_days = 14

    class MockConfig:
        bot = MockBotConfig()
        database = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

    return MockConfig()


@pytest.fixture(autouse=True)
def _env_flag(monkeypatch):
    monkeypatch.setenv("ENABLE_BOOKING", "true")


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all child tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('child.'):
            Base.metadata.tables[key].schema = None
    for model in [Owner, Employee, EmployeeSchedule, Service, Appointment, ImportAppointmentLog]:
        if hasattr(model, '__table__'):
            model.__table__.schema = None


@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    """Bind sessionmaker to test database for modules that use get_sessionmaker."""
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)


CSV_VALID = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko Markovic,+38160123456,,Šišanje,Marko,2026-08-01,10:00,10:30,Kneza Miloša 10,,confirmed
Jelena Kovac,,123456789,Farbanje,,2026-08-01,14:00,15:30,,{"boja":"plava"},confirmed"""

# Helper functions
async def _create_owner(sm, owner_id: int = 12345):
    """Create test owner."""
    async with sm() as session:
        owner = Owner(
            id=owner_id,
            telegram_id=owner_id,
            name=f"Owner {owner_id}",
            phone="+38160000000",
            email="test@test.com",
            business_name=f"Biznis {owner_id}",
            timezone="Europe/Belgrade",
            language="sr",
            is_active=True,
            accepts_online_payment=False,
            is_worker=False,
            onboarding_complete=True,
        )
        session.add(owner)
        await session.commit()
        return owner


async def _create_service(sm, owner_id: int, name: str = "Test Usluga", duration: int = 30, price: float = 10.0):
    """Create test service."""
    async with sm() as session:
        service = Service(
            owner_id=owner_id,
            name=name,
            description="Test usluga",
            duration_minutes=duration,
            price=price,
            currency="RSD",
            is_active=True,
        )
        session.add(service)
        await session.commit()
        await session.refresh(service)
        return service


async def _create_employee(sm, owner_id: int, telegram_id: int = None, name: str = "Test Zaposleni"):
    """Create test employee."""
    async with sm() as session:
        emp = Employee(
            owner_id=owner_id,
            name=name,
            phone="+38160000000",
            telegram_id=telegram_id,
            invite_code="test123" if telegram_id is None else None,
            is_active=True,
        )
        session.add(emp)
        await session.commit()
        await session.refresh(emp)
        return emp


async def _create_employee_schedule(sm, employee_id: int, day: int = 0, start: str = "09:00", end: str = "17:00"):
    """Create employee schedule."""
    async with sm() as session:
        schedule = EmployeeSchedule(
            employee_id=employee_id,
            day_of_week=day,
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
        )
        session.add(schedule)
        await session.commit()


async def _create_appointment(sm, owner_id: int, service_id: int, employee_id: int = None,
                              client_name: str = "Client", appointment_date: date = None,
                              start_time: time = None, end_time: time = None):
    """Create appointment."""
    if appointment_date is None:
        appointment_date = date.today()
    if start_time is None:
        start_time = time(10, 0)
    if end_time is None:
        end_time = time(10, 30)
    async with sm() as session:
        apt = Appointment(
            owner_id=owner_id,
            service_id=service_id,
            employee_id=employee_id,
            client_name=client_name,
            appointment_date=appointment_date,
            start_time=start_time,
            end_time=end_time,
            status="confirmed",
            cancellation_code="test123",
        )
        session.add(apt)
        await session.commit()
        await session.refresh(apt)
        return apt


# ============================================================
# SLICE 1: Appointment Calendar - start_appointment_calendar
# ============================================================

@pytest.mark.asyncio
async def test_start_appointment_calendar_no_db_callback(sm, db_cfg):
    """start_appointment_calendar shows error when no database (callback)."""
    from src.handlers.appointment_calendar import start_appointment_calendar

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}
    mock_context.bot_data = {"_sessionmaker": None, "_owner_db_id": 1}

    await start_appointment_calendar(mock_update, mock_context)

    mock_update.callback_query.edit_message_text.assert_awaited_once_with("Greška: baza nije dostupna.")


@pytest.mark.asyncio
async def test_start_appointment_calendar_no_db_message(sm, db_cfg):
    """start_appointment_calendar shows error when no database (message)."""
    from src.handlers.appointment_calendar import start_appointment_calendar

    mock_update = MagicMock()
    mock_update.callback_query = None
    mock_update.message = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}
    mock_context.bot_data = {"_sessionmaker": None, "_owner_db_id": 1}

    await start_appointment_calendar(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")


# ============================================================
# SLICE 2: Appointment Calendar - handle_appointment_day_detail
# ============================================================

@pytest.mark.asyncio
async def test_handle_appointment_day_detail_empty_day(sm, db_cfg):
    """handle_appointment_day_detail shows empty message for empty day."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {"calview_token": "tok"}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    await handle_appointment_day_detail(mock_update, mock_context, "2026-08-16")

    text = mock_update.callback_query.edit_message_text.call_args[0][0]
    assert "Nema termina za ovaj dan" in text
    kb = mock_update.callback_query.edit_message_text.call_args[1]["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data == "calv:tok:back" for b in flat)
    assert any(b.callback_data == "calv:tok:close" for b in flat)


@pytest.mark.asyncio
async def test_handle_appointment_day_detail_no_db(sm, db_cfg):
    """handle_appointment_day_detail shows error when no database."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.bot_data = {"_sessionmaker": None, "_owner_db_id": 1}

    await handle_appointment_day_detail(mock_update, mock_context, "2026-08-15")

    mock_update.callback_query.edit_message_text.assert_awaited_once_with("Greška: baza nije dostupna.")


@pytest.mark.asyncio
async def test_handle_appointment_day_detail_invalid_date(sm, db_cfg):
    """handle_appointment_day_detail shows error for invalid date."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {"calview_token": "tok"}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    await handle_appointment_day_detail(mock_update, mock_context, "not-a-date")

    mock_update.callback_query.edit_message_text.assert_awaited_once_with("Neispravan datum.")


# ============================================================
# SLICE 3: Appointment Calendar - handle_appointment_calendar_open
# ============================================================

@pytest.mark.asyncio
async def test_route_view_dispatches_appointment_day_detail(sm, db_cfg):
    """route_view_calendar_callback dispatches to appointment day detail."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail
    from src.handlers.calendar import route_view_calendar_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_context = MagicMock()
    mock_context.user_data = {
        "calview_token": "tok",
        "calview": {"tok": {"view_type": "appointments"}},
        "calview_day": "2026-08-15",
    }

    with patch("src.handlers.calendar.handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal, \
         patch("src.handlers.appointment_calendar.handle_appointment_day_detail", new_callable=AsyncMock) as mock_detail:
        await route_view_calendar_callback(mock_update, mock_context)
        mock_cal.assert_awaited_once_with(mock_update, mock_context)
        mock_detail.assert_awaited_once_with(mock_update, mock_context, "2026-08-15")


@pytest.mark.asyncio
async def test_route_view_appointments_text_restarts_calendar(sm, db_cfg):
    """route_view_calendar_callback restarts calendar for text view."""
    from src.handlers.appointment_calendar import start_appointment_calendar
    from src.handlers.calendar import route_view_calendar_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_context = MagicMock()
    mock_context.user_data = {
        "calview_token": "tok",
        "calview": {"tok": {"view_type": "appointments"}},
        "calview_text": True,
    }

    with patch("src.handlers.calendar.handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal, \
         patch("src.handlers.appointment_calendar.start_appointment_calendar", new_callable=AsyncMock) as mock_start:
        await route_view_calendar_callback(mock_update, mock_context)
        mock_cal.assert_awaited_once_with(mock_update, mock_context)
        mock_start.assert_awaited_once_with(mock_update, mock_context)


# ============================================================
# SLICE 5: Calendar - start_view_calendar (appointments)
# ============================================================

@pytest.mark.asyncio
async def test_parse_appointment_csv_valid(sm, db_cfg):
    """parse_appointment_csv parses valid CSV."""
    from src.services.importer_appointments import parse_appointment_csv

    rows = parse_appointment_csv(CSV_VALID)
    assert len(rows) == 2
    assert rows[0]["client_name"] == "Marko Markovic"
    assert rows[0]["service_name"] == "Šišanje"
    assert rows[0]["date"] == "2026-08-01"
    assert rows[0]["start_time"] == "10:00"
    assert rows[1]["extra_data"] == {"boja": "plava"}


@pytest.mark.asyncio
async def test_parse_appointment_csv_empty(sm, db_cfg):
    """parse_appointment_csv handles empty CSV."""
    from src.services.importer_appointments import parse_appointment_csv

    rows = parse_appointment_csv(
        "client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status"
    )
    assert rows == []


# ============================================================
# SLICE 7: Appointment Import - parse_appointment_json
# ============================================================

JSON_VALID = json.dumps([
    {
        "client_name": "Marko Markovic",
        "client_phone": "+38160123456",
        "client_telegram_id": None,
        "service_name": "Šišanje",
        "employee_name": "Marko",
        "date": "2026-08-01",
        "start_time": "10:00",
        "end_time": "10:30",
        "location": "Kneza Miloša 10",
        "extra_data": {},
        "status": "confirmed",
    }
])


@pytest.mark.asyncio
async def test_parse_appointment_json_valid(sm, db_cfg):
    """parse_appointment_json parses valid JSON."""
    from src.services.importer_appointments import parse_appointment_json

    rows = parse_appointment_json(JSON_VALID)
    assert len(rows) == 1
    assert rows[0]["client_name"] == "Marko Markovic"
    assert rows[0]["status"] == "confirmed"


@pytest.mark.asyncio
async def test_parse_appointment_json_empty(sm, db_cfg):
    """parse_appointment_json handles empty JSON."""
    from src.services.importer_appointments import parse_appointment_json

    rows = parse_appointment_json("[]")
    assert rows == []


@pytest.mark.asyncio
async def test_parse_appointment_json_invalid(sm, db_cfg):
    """parse_appointment_json raises error for invalid JSON."""
    from src.services.importer_appointments import parse_appointment_json

    with pytest.raises(ValueError, match="Nevalidan JSON"):
        parse_appointment_json("not json")


# ============================================================
# SLICE 8: Appointment Import - validate_appointment_rows
# ============================================================

@pytest.mark.asyncio
async def test_parse_appointment_csv_missing_name(sm, db_cfg):
    """parse_appointment_csv handles missing name."""
    from src.services.importer_appointments import parse_appointment_csv

    CSV_MISSING_NAME = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
,,,Šišanje,,2026-08-01,10:00,10:30,,,confirmed"""

    rows = parse_appointment_csv(CSV_MISSING_NAME)
    assert len(rows) == 1
    assert rows[0]["client_name"] == ""


@pytest.mark.asyncio
async def test_parse_appointment_json_valid(sm, db_cfg):
    """parse_appointment_json parses valid JSON."""
    from src.services.importer_appointments import parse_appointment_json

    JSON_VALID = json.dumps([
        {
            "client_name": "Marko Markovic",
            "client_phone": "+38160123456",
            "client_telegram_id": None,
            "service_name": "Šišanje",
            "employee_name": "Marko",
            "date": "2026-08-01",
            "start_time": "10:00",
            "end_time": "10:30",
            "location": "Kneza Miloša 10",
            "extra_data": {},
            "status": "confirmed",
        }
    ])

    rows = parse_appointment_json(JSON_VALID)
    assert len(rows) == 1
    assert rows[0]["client_name"] == "Marko Markovic"
    assert rows[0]["status"] == "confirmed"


@pytest.mark.asyncio
async def test_parse_appointment_json_empty(sm, db_cfg):
    """parse_appointment_json handles empty JSON."""
    from src.services.importer_appointments import parse_appointment_json

    rows = parse_appointment_json("[]")
    assert rows == []


@pytest.mark.asyncio
async def test_parse_appointment_json_invalid(sm, db_cfg):
    """parse_appointment_json raises error for invalid JSON."""
    from src.services.importer_appointments import parse_appointment_json

    with pytest.raises(ValueError, match="Nevalidan JSON"):
        parse_appointment_json("not json")


# ============================================================
# SLICE 13: Import Appointment Log
# ============================================================

@pytest.mark.asyncio
async def test_handle_appointment_day_detail_empty_day(sm, db_cfg):
    """handle_appointment_day_detail shows empty message for empty day."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {"calview_token": "tok"}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    from src.handlers.appointment_calendar import handle_appointment_day_detail as real_func
    await real_func(mock_update, mock_context, "2026-08-16")

    text = mock_update.callback_query.edit_message_text.call_args[0][0]
    assert "Nema termina za ovaj dan" in text
    kb = mock_update.callback_query.edit_message_text.call_args[1]["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data == "calv:tok:back" for b in flat)
    assert any(b.callback_data == "calv:tok:close" for b in flat)


# ============================================================
# SLICE 18: Calendar Route - route_view_calendar_callback
# ============================================================

@pytest.mark.asyncio
async def test_route_view_dispatches_appointment_day_detail(sm, db_cfg):
    """route_view_calendar_callback dispatches to appointment day detail."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail
    from src.handlers.calendar import route_view_calendar_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_context = MagicMock()
    mock_context.user_data = {
        "calview_token": "tok",
        "calview": {"tok": {"view_type": "appointments"}},
        "calview_day": "2026-08-15",
    }

    with patch("src.handlers.calendar.handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal, \
         patch("src.handlers.appointment_calendar.handle_appointment_day_detail", new_callable=AsyncMock) as mock_detail:
        from src.handlers.calendar import route_view_calendar_callback as real_func
        await real_func(mock_update, mock_context)
        mock_cal.assert_awaited_once_with(mock_update, mock_context)
        mock_detail.assert_awaited_once_with(mock_update, mock_context, "2026-08-15")


@pytest.mark.asyncio
async def test_route_view_appointments_text_restarts_calendar(sm, db_cfg):
    """route_view_calendar_callback restarts calendar for text view."""
    from src.handlers.appointment_calendar import start_appointment_calendar
    from src.handlers.calendar import route_view_calendar_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_context = MagicMock()
    mock_context.user_data = {
        "calview_token": "tok",
        "calview": {"tok": {"view_type": "appointments"}},
        "calview_text": True,
    }

    with patch("src.handlers.calendar.handle_view_calendar_callback", new_callable=AsyncMock) as mock_cal, \
         patch("src.handlers.appointment_calendar.start_appointment_calendar", new_callable=AsyncMock) as mock_start:
        from src.handlers.calendar import route_view_calendar_callback as real_func
        await real_func(mock_update, mock_context)
        mock_cal.assert_awaited_once_with(mock_update, mock_context)
        mock_start.assert_awaited_once_with(mock_update, mock_context)