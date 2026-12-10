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
async def test_start_appointment_calendar_marks_priority(sm, db_cfg):
    """start_appointment_calendar marks confirmed and completed appointments."""
    from src.handlers.appointment_calendar import start_appointment_calendar

    await _create_owner(sm, 1)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Ana")

    d_conf = date.today().replace(day=10)
    d_comp = date.today().replace(day=20)

    await _create_appointment(sm, 1, 1, 1, "Pera Peric", d_conf, time(10, 0), time(10, 30))
    await _create_appointment(sm, 1, 1, 1, "Marko Markovic", d_comp, time(12, 0), time(12, 30))

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    await start_appointment_calendar(mock_update, mock_context)

    token = mock_context.user_data["calview_token"]
    marked = mock_context.user_data["calview"][token]["marked"]
    assert marked[d_conf] == "🔴"
    assert marked[d_comp] == "🟢"
    assert mock_context.user_data["calview"][token]["view_type"] == "appointments"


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
async def test_handle_appointment_day_detail_renders_rows(sm, db_cfg):
    """handle_appointment_day_detail renders appointment rows."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail

    await _create_owner(sm, 1)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Ana Jovanovic")

    d = date(2026, 8, 15)
    await _create_appointment(sm, 1, 1, 1, "Pera Peric", d, time(10, 0), time(10, 30))
    await _create_appointment(sm, 1, 1, 1, "Marko Markovic", d, time(12, 0), time(12, 30))

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {"calview_token": "tok"}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    await handle_appointment_day_detail(mock_update, mock_context, "2026-08-15")

    text = mock_update.callback_query.edit_message_text.call_args[0][0]
    assert "15.08.2026" in text
    assert "Pera Peric" in text
    assert "Ana Jovanovic" in text
    kb = mock_update.callback_query.edit_message_text.call_args[1]["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data.startswith("edit_sel:") for b in flat)
    assert any(b.callback_data == "calv:tok:back" for b in flat)
    assert any(b.callback_data == "calv:tok:close" for b in flat)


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
async def test_handle_appointment_calendar_open(sm, db_cfg):
    """handle_appointment_calendar_open opens calendar."""
    from src.handlers.appointment_calendar import handle_appointment_calendar_open

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    await handle_appointment_calendar_open(mock_update, mock_context)

    mock_update.callback_query.answer.assert_awaited_once()
    token = mock_context.user_data["calview_token"]
    assert mock_context.user_data["calview"][token]["view_type"] == "appointments"
    mock_update.callback_query.edit_message_text.assert_awaited_once()


# ============================================================
# SLICE 4: Calendar Route - route_view_calendar_callback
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
async def test_start_view_calendar_stores_view_type(sm, db_cfg):
    """start_view_calendar stores view_type in user_data."""
    from src.handlers.calendar import start_view_calendar

    mock_update = MagicMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 1
    mock_update.message = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}

    await start_view_calendar(
        mock_update,
        mock_context,
        marked={date(2026, 8, 10): "🔴"},
        view_type="appointments",
    )

    token = mock_context.user_data["calview_token"]
    assert mock_context.user_data["calview"][token]["view_type"] == "appointments"


@pytest.mark.asyncio
async def test_start_view_calendar_renders_via_callback_when_no_message(sm, db_cfg):
    """start_view_calendar renders via callback when no message."""
    from src.handlers.calendar import start_view_calendar

    mock_update = MagicMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 1
    mock_update.message = None
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}

    await start_view_calendar(
        mock_update,
        mock_context,
        marked={date(2026, 8, 10): "🔴"},
        view_type="appointments",
    )

    mock_update.callback_query.edit_message_text.assert_awaited_once()
    text = mock_update.callback_query.edit_message_text.call_args[0][0]
    assert "potvrđeni" in text


@pytest.mark.asyncio
async def test_start_view_calendar_appointments_legend(sm, db_cfg):
    """start_view_calendar shows appointments legend."""
    from src.handlers.calendar import start_view_calendar

    mock_update = MagicMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 1
    mock_update.message = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}

    await start_view_calendar(mock_update, mock_context, marked={}, view_type="appointments")

    text = mock_update.message.reply_text.call_args[0][0]
    assert "potvrđeni" in text
    assert "završeni" in text


# ============================================================
# SLICE 6: Appointment Import - parse_appointment_csv
# ============================================================

CSV_VALID = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko Markovic,+38160123456,,Šišanje,Marko,2026-08-01,10:00,10:30,Kneza Miloša 10,,confirmed
Jelena Kovac,,123456789,Farbanje,,2026-08-01,14:00,15:30,,{"boja":"plava"},confirmed"""

CSV_MISSING_NAME = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
,,,Šišanje,,2026-08-01,10:00,10:30,,,confirmed"""

CSV_INVALID_SERVICE = """client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status
Marko,,,NepostojecaUsluga,,2026-08-01,10:00,10:30,,,confirmed"""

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
async def test_validate_appointment_rows_valid(sm, db_cfg):
    """validate_appointment_rows validates valid rows."""
    from src.services.importer_appointments import validate_appointment_rows, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    svc2 = await _create_service(sm, 1, "Farbanje", 45, 20.0)
    emp = await _create_employee(sm, 1, name="Marko")

    rows = parse_appointment_csv(CSV_VALID)

    valid, errors = await validate_appointment_rows(sm, 1, rows)

    assert len(valid) == 2
    assert len(errors) == 0


@pytest.mark.asyncio
async def test_validate_appointment_rows_missing_name(sm, db_cfg):
    """validate_appointment_rows catches missing client name."""
    from src.services.importer_appointments import validate_appointment_rows, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)

    rows = parse_appointment_csv(CSV_MISSING_NAME)

    valid, errors = await validate_appointment_rows(sm, 1, rows)

    assert len(valid) == 0
    assert len(errors) == 1
    assert "client_name" in errors[0]


@pytest.mark.asyncio
async def test_validate_appointment_rows_invalid_service(sm, db_cfg):
    """validate_appointment_rows catches invalid service."""
    from src.services.importer_appointments import validate_appointment_rows, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)

    rows = parse_appointment_csv(CSV_INVALID_SERVICE)

    valid, errors = await validate_appointment_rows(sm, 1, rows)

    assert len(valid) == 0
    assert len(errors) == 1
    assert "service" in errors[0].lower()


# ============================================================
# SLICE 9: Appointment Import - import_appointments
# ============================================================

@pytest.mark.asyncio
async def test_import_appointments_imports_valid(sm, db_cfg):
    """import_appointments imports valid appointments."""
    from src.services.importer_appointments import import_appointments, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    svc2 = await _create_service(sm, 1, "Farbanje", 45, 20.0)
    emp = await _create_employee(sm, 1, name="Marko")

    rows = parse_appointment_csv(CSV_VALID)

    result = await import_appointments(sm, 1, rows)

    assert result.imported == 2
    assert result.conflicts == 0

    # Verify in database
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.owner_id == 1))
        appointments = list(result.scalars().all())
        assert len(appointments) == 2


@pytest.mark.asyncio
async def test_import_appointments_handles_conflicts(sm, db_cfg):
    """import_appointments handles conflicts."""
    from src.services.importer_appointments import import_appointments, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Marko")

    # First import
    rows = parse_appointment_csv(CSV_VALID)
    await import_appointments(sm, 1, rows)

    # Second import with same data
    rows2 = parse_appointment_csv(CSV_VALID)
    result = await import_appointments(sm, 1, rows2)

    assert result.conflicts == 2
    assert result.imported == 0


# ============================================================
# SLICE 10: Appointment Import - undo_import
# ============================================================

@pytest.mark.asyncio
async def test_undo_import_removes_imported(sm, db_cfg):
    """undo_import removes imported appointments."""
    from src.services.importer_appointments import import_appointments, undo_import, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Marko")

    rows = parse_appointment_csv(CSV_VALID)
    result = await import_appointments(sm, 1, rows)

    log_id = result.imported_ids.split(",")[0]

    # Undo
    await undo_import(sm, 1, int(log_id))

    # Verify removed
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.owner_id == 1))
        appointments = list(result.scalars().all())
        assert len(appointments) == 0


# ============================================================
# SLICE 11: Appointment Import - undo_import edge cases
# ============================================================

@pytest.mark.asyncio
async def test_undo_import_nonexistent_log(sm, db_cfg):
    """undo_import handles nonexistent log."""
    from src.services.importer_appointments import undo_import

    result = await undo_import(sm, 1, 99999)
    assert result == "Log uvoza nije pronađen."


@pytest.mark.asyncio
async def test_undo_import_wrong_owner(sm, db_cfg):
    """undo_import rejects wrong owner."""
    from src.services.importer_appointments import undo_import, import_appointments, parse_appointment_csv

    await _create_owner(sm, 1)
    await _create_owner(sm, 2)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Marko")

    rows = parse_appointment_csv(CSV_VALID)
    result = await import_appointments(sm, 1, rows)

    log_id = result.imported_ids.split(",")[0]

    # Try to undo from owner 2
    result = await undo_import(sm, 2, int(log_id))
    assert result == "Log uvoza ne pripada ovom vlasniku."


# ============================================================
# SLICE 12: Appointment Import CSV edge cases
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
async def test_import_creates_log_entry(sm, db_cfg):
    """import_appointments creates ImportAppointmentLog entry."""
    from src.services.importer_appointments import import_appointments, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Marko")

    rows = parse_appointment_csv(CSV_VALID)
    result = await import_appointments(sm, 1, rows)

    async with sm() as session:
        log = await session.execute(
            select(ImportAppointmentLog).where(ImportAppointmentLog.owner_id == 1)
        )
        log = log.scalar_one_or_none()
        assert log is not None
        assert log.imported_appointments == 2
        assert log.total_rows == 2
        assert log.status == "completed"


# ============================================================
# SLICE 14: Appointment Calendar - handle_appointment_calendar_open
# ============================================================

@pytest.mark.asyncio
async def test_handle_appointment_calendar_open(sm, db_cfg):
    """handle_appointment_calendar_open opens calendar."""
    from src.handlers.appointment_calendar import handle_appointment_calendar_open

    await _create_owner(sm, 1)

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    from src.handlers.appointment_calendar import handle_appointment_calendar_open as real_func
    await real_func(MagicMock(), mock_context)

    mock_update.callback_query.answer.assert_awaited_once()
    token = mock_context.user_data["calview_token"]
    assert mock_context.user_data["calview"][token]["view_type"] == "appointments"
    mock_update.callback_query.edit_message_text.assert_awaited_once()


# ============================================================
# SLICE 13: Appointment Import - undo_import
# ============================================================

@pytest.mark.asyncio
async def test_undo_import_removes_imported(sm, db_cfg):
    """undo_import removes imported appointments."""
    from src.services.importer_appointments import import_appointments, undo_import, parse_appointment_csv

    await _create_owner(sm, 1)
    svc = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Marko")

    rows = parse_appointment_csv(CSV_VALID)
    result = await import_appointments(sm, 1, rows)

    log_id = result.imported_ids.split(",")[0]

    # Undo
    await undo_import(sm, 1, int(log_id))

    # Verify removed
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.owner_id == 1))
        appointments = list(result.scalars().all())
        assert len(appointments) == 0


# ============================================================
# SLICE 15: Calendar - start_view_calendar (appointments)
# ============================================================

@pytest.mark.asyncio
async def test_start_view_calendar_stores_view_type(sm, db_cfg):
    """start_view_calendar stores view_type in user_data."""
    from src.handlers.calendar import start_view_calendar

    mock_update = MagicMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 1
    mock_update.message = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}

    from src.handlers.calendar import start_view_calendar as real_func
    await real_func(
        mock_update,
        mock_context,
        marked={date(2026, 8, 10): "🔴"},
        view_type="appointments",
    )

    token = mock_context.user_data["calview_token"]
    assert mock_context.user_data["calview"][token]["view_type"] == "appointments"


@pytest.mark.asyncio
async def test_start_view_calendar_renders_via_callback_when_no_message(sm, db_cfg):
    """start_view_calendar renders via callback when no message."""
    from src.handlers.calendar import start_view_calendar

    mock_update = MagicMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 1
    mock_update.message = None
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}

    from src.handlers.calendar import start_view_calendar as real_func
    await real_func(
        mock_update,
        mock_context,
        marked={date(2026, 8, 10): "🔴"},
        view_type="appointments",
    )

    mock_update.callback_query.edit_message_text.assert_awaited_once()
    text = mock_update.callback_query.edit_message_text.call_args[0][0]
    assert "potvrđeni" in text


@pytest.mark.asyncio
async def test_start_view_calendar_appointments_legend(sm, db_cfg):
    """start_view_calendar shows appointments legend."""
    from src.handlers.calendar import start_view_calendar

    mock_update = MagicMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 1
    mock_update.message = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}

    from src.handlers.calendar import start_view_calendar as real_func
    await real_func(mock_update, mock_context, marked={}, view_type="appointments")

    text = mock_update.message.reply_text.call_args[0][0]
    assert "potvrđeni" in text
    assert "završeni" in text


# ============================================================
# SLICE 16: Appointment Calendar - start_appointment_calendar
# ============================================================

@pytest.mark.asyncio
async def test_start_appointment_calendar_marks_priority(sm, db_cfg):
    """start_appointment_calendar marks confirmed and completed appointments."""
    from src.handlers.appointment_calendar import start_appointment_calendar

    await _create_owner(sm, 1)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Ana")

    d_conf = date.today().replace(day=10)
    d_comp = date.today().replace(day=20)

    await _create_appointment(sm, 1, 1, 1, "Pera Peric", d_conf, time(10, 0), time(10, 30))
    await _create_appointment(sm, 1, 1, 1, "Marko Markovic", d_comp, time(12, 0), time(12, 30))

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    from src.handlers.appointment_calendar import start_appointment_calendar as real_func
    await real_func(mock_update, mock_context)

    token = mock_context.user_data["calview_token"]
    marked = mock_context.user_data["calview"][token]["marked"]
    assert marked[d_conf] == "🔴"
    assert marked[d_comp] == "🟢"
    assert mock_context.user_data["calview"][token]["view_type"] == "appointments"


# ============================================================
# SLICE 17: Appointment Calendar - handle_appointment_day_detail
# ============================================================

@pytest.mark.asyncio
async def test_handle_appointment_day_detail_renders_rows(sm, db_cfg):
    """handle_appointment_day_detail renders appointment rows."""
    from src.handlers.appointment_calendar import handle_appointment_day_detail

    await _create_owner(sm, 1)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    emp = await _create_employee(sm, 1, name="Ana Jovanovic")

    d = date(2026, 8, 15)
    await _create_appointment(sm, 1, 1, 1, "Pera Peric", d, time(10, 0), time(10, 30))
    await _create_appointment(sm, 1, 1, 1, "Marko Markovic", d, time(12, 0), time(12, 30))

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()
    mock_update.callback_query.edit_message_text = AsyncMock()

    mock_context = MagicMock()
    mock_context.user_data = {"calview_token": "tok"}
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    from src.handlers.appointment_calendar import handle_appointment_day_detail as real_func
    await real_func(mock_update, mock_context, "2026-08-15")

    text = mock_update.callback_query.edit_message_text.call_args[0][0]
    assert "15.08.2026" in text
    assert "Pera Peric" in text
    assert "Ana Jovanovic" in text
    kb = mock_update.callback_query.edit_message_text.call_args[1]["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    assert any(b.callback_data.startswith("edit_sel:") for b in flat)
    assert any(b.callback_data == "calv:tok:back" for b in flat)
    assert any(b.callback_data == "calv:tok:close" for b in flat)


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