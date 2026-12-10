"""Integration tests for booking flow (handlers/booking).

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

import pytest
from datetime import date, time, timedelta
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
    Service,
    Employee,
    EmployeeSchedule,
    Appointment,
    Schedule,
    Location,
)
from src.models.father import BotRegistry

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Service, Employee, EmployeeSchedule, Appointment, Schedule, Location, BotRegistry]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None


@pytest.fixture
def db_cfg():
    from src.config import Config, DatabaseConfig, BotConfig, ServiceItem, ScheduleItem
    
    # Create a mock bot config with required attributes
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
        owner_id = 1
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
        owner_id = 1
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        booking_horizon_days = 14
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0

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
    for model in [Owner, Service, Employee, EmployeeSchedule, Appointment, Schedule, Location, BotRegistry]:
        if hasattr(model, '__table__'):
            model.__table__.schema = None


@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    """Bind sessionmaker to test database for modules that use get_sessionmaker."""
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)


# Helper functions
async def _create_owner(sm, owner_id: int = 1):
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


async def _create_bot_registry(sm, bot_id: str, owner_id: int):
    """Create bot registry entry."""
    async with sm() as session:
        bot = BotRegistry(
            bot_id=bot_id,
            token_encrypted="test_token",
            owner_telegram_id=12345,
            template="frizer",
            status="active",
            is_active=True,
            cross_template_enabled=False,
        )
        session.add(bot)
        await session.commit()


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


async def _create_employee(sm, owner_id: int, name: str = "Test Zaposleni"):
    """Create test employee."""
    async with sm() as session:
        emp = Employee(
            owner_id=owner_id,
            name=name,
            phone="+38160000000",
            is_active=True,
        )
        session.add(emp)
        await session.commit()
        await session.refresh(emp)
        return emp


async def _create_employee_schedule(sm, employee_id: int, day: int = 0, start: str = "09:00", end: str = "17:00"):
    """Create employee schedule."""
    from datetime import time
    async with sm() as session:
        schedule = EmployeeSchedule(
            employee_id=employee_id,
            day_of_week=day,
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
        )
        session.add(schedule)
        await session.commit()


async def _create_schedule(sm, owner_id: int, day: int = 0, start: str = "09:00", end: str = "17:00"):
    """Create schedule for owner."""
    from datetime import time
    async with sm() as session:
        schedule = Schedule(
            owner_id=owner_id,
            day_of_week=day,
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
            is_active=True,
        )
        session.add(schedule)
        await session.commit()


async def _create_location(sm, owner_id: int, name: str = "Lokacija 1"):
    """Create location."""
    async with sm() as session:
        loc = Location(
            owner_id=owner_id,
            name=name,
            address="Adresa 123",
            is_active=True,
        )
        session.add(loc)
        await session.commit()
        await session.refresh(loc)
        return loc


async def _create_bot_data(sm, bot_id: str, owner_id: int):
    """Create bot registry with proper config."""
    await _create_bot_registry(sm, bot_id, owner_id)


# ============================================================
# SLICE 1: show_services_for_booking
# ============================================================

@pytest.mark.asyncio
async def test_show_services_for_booking_no_services(sm, db_cfg):
    """show_services_for_booking shows 'no services' message when none exist."""
    from src.handlers.booking.booking_core import show_services_for_booking

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)

    from unittest.mock import AsyncMock, MagicMock
    from telegram import Update

    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.callback_query = None

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        user_data = {}

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    from src.handlers.booking import load_config
    from unittest.mock import patch

    with patch("src.handlers.booking.load_config", return_value=db_cfg):
        await show_services_for_booking(update, mock_context)
        update.message.reply_text.assert_awaited_once_with("Trenutno nema dostupnih usluga.")


@pytest.mark.asyncio
async def test_show_services_for_booking_with_services(sm, db_cfg):
    """show_services_for_booking shows services when they exist."""
    from src.handlers.booking.booking_core import show_services_for_booking

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    await _create_service(sm, 1, "Šišanje", 30, 15.0)

    from unittest.mock import AsyncMock, MagicMock
    from telegram import Update

    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.callback_query = None

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        user_data = {}

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    from src.handlers.booking import load_config
    from unittest.mock import patch

    with patch("src.handlers.booking.load_config", return_value=db_cfg):
        await show_services_for_booking(update, mock_context)
        update.message.reply_text.assert_awaited_once()
        call_args = update.message.reply_text.call_args
        assert "Izaberite uslugu" in call_args[0][0]


# ============================================================
# SLICE 2: _get_active_services
# ============================================================

@pytest.mark.asyncio
async def test_get_active_services_returns_active_only(sm, db_cfg):
    """_get_active_services returns only active services."""
    from src.handlers.booking.queries import _get_active_services

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    await _create_service(sm, 1, "Aktivna", 30, 10.0)
    await _create_service(sm, 1, "Neaktivna", 30, 10.0)

    async with sm() as session:
        inactive = (await session.execute(
            select(Service).where(Service.name == "Neaktivna")
        )).scalar_one()
        inactive.is_active = False
        await session.commit()

    from src.config import Config, DatabaseConfig, BotConfig, ServiceItem, ScheduleItem
    cfg = type("Config", (), {"bot": type("BotConfig", (), {"owner_id": 1, "services": [], "schedule": [], "locations": {}, "booking_horizon_days": 14, "schedule": []})(), "database": DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")})
    cfg.bot = type('obj', (object,), {'owner_id': 1})()

    services = await _get_active_services(sm, cfg)
    names = [s.name for s in services]
    assert "Aktivna" in names
    assert "Neaktivna" not in names


@pytest.mark.asyncio
async def test_get_active_services_uses_db_when_available(sm, db_cfg):
    """_get_active_services uses DB services when available."""
    from src.handlers.booking.queries import _get_active_services

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    # Only DB services, no config services
    await _create_service(sm, 1, "DB Usluga", 30, 10.0)

    from src.config import Config, DatabaseConfig, BotConfig, ServiceItem, ScheduleItem
    cfg = type("Config", (), {"bot": type("BotConfig", (), {"owner_id": 1, "services": [], "schedule": [], "locations": {}, "booking_horizon_days": 14, "schedule": []})(), "database": DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")})
    cfg.bot = type('obj', (object,), {'owner_id': 1, 'services': []})()

    services = await _get_active_services(sm, cfg)
    names = [s.name for s in services]
    assert "DB Usluga" in names


# ============================================================
# SLICE 3: _build_service_keyboard
# ============================================================

@pytest.mark.asyncio
async def test_build_service_keyboard_creates_buttons(sm, db_cfg):
    """_build_service_keyboard creates inline buttons for services."""
    from src.handlers.booking.keyboards import _build_service_keyboard
    from src.models.child import Service

    services = [
        Service(id=1, name="Usluga 1", duration_minutes=30, price=10.0, currency="RSD", is_active=True),
        Service(id=2, name="Usluga 2", duration_minutes=60, price=20.0, currency="RSD", is_active=True),
    ]
    prices = ["10.00 RSD", "20.00 RSD"]

    from src.handlers.booking.keyboards import _build_service_keyboard
    markup = _build_service_keyboard(services, ["10.00 RSD", "20.00 RSD"])
    
    assert markup is not None
    assert len(markup.inline_keyboard) == 3  # Two services + cancel button = three rows
    for row in markup.inline_keyboard:
        assert len(row) == 1  # One button per row


# ============================================================
# SLICE 4: _get_employees_for_service
# ============================================================

@pytest.mark.asyncio
async def test_get_employees_for_service_returns_active(sm, db_cfg):
    """_get_employees_for_service returns active employees for service."""
    from src.handlers.booking import _get_employees_for_service

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    service = await _create_service(sm, 1, "Test Usluga", 30, 10.0)
    emp1 = await _create_employee(sm, 1, "Zaposleni 1")
    emp2 = await _create_employee(sm, 1, "Zaposleni 2")

    async with sm() as session:
        emp2 = (await session.execute(
            select(Employee).where(Employee.name == "Zaposleni 2")
        )).scalar_one()
        emp2.is_active = False
        await session.commit()

    from src.config import Config, DatabaseConfig, BotConfig, ServiceItem, ScheduleItem
    cfg = type("Config", (), {"bot": type("BotConfig", (), {"owner_id": 1, "services": [], "schedule": [], "locations": {}, "booking_horizon_days": 14, "schedule": []})(), "database": DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")})
    cfg.bot = type('obj', (object,), {'owner_id': 1})()

    employees = await _get_employees_for_service(sm, cfg, type('obj', (object,), {'id': service.id, 'name': 'Test Usluga'})())
    names = [e.name for e in employees]
    assert "Zaposleni 1" in names
    assert "Zaposleni 2" not in names


# ============================================================
# SLICE 5: _get_locations_for_owner
# ============================================================

@pytest.mark.asyncio
async def test_get_locations_for_owner_returns_active(sm, db_cfg):
    """_get_locations_for_owner returns active locations."""
    from src.handlers.booking import _get_locations_for_owner

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    await _create_location(sm, 1, "Lokacija 1")
    await _create_location(sm, 1, "Lokacija 2")

    async with sm() as session:
        loc2 = (await session.execute(
            select(Location).where(Location.name == "Lokacija 2")
        )).scalar_one()
        loc2.is_active = False
        await session.commit()

    from src.config import Config, DatabaseConfig, BotConfig, ServiceItem, ScheduleItem
    cfg = type("Config", (), {"bot": type("BotConfig", (), {"owner_id": 1, "services": [], "schedule": [], "locations": {}, "booking_horizon_days": 14, "schedule": []})(), "database": DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")})
    cfg.bot = type('obj', (object,), {'owner_id': 1})()

    locations = await _get_locations_for_owner(sm, cfg)
    names = [l.name for l in locations]
    assert "Lokacija 1" in names
    assert "Lokacija 2" not in names


# ============================================================
# SLICE 6: _get_available_slots
# ============================================================

@pytest.mark.asyncio
async def test_get_available_slots_returns_slots(sm, db_cfg):
    """_get_available_slots returns available time slots."""
    from src.handlers.booking import _get_available_slots
    from datetime import date, time, timedelta
    from src.services.scheduler import Slot

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    service = await _create_service(sm, 1, "Test", 30, 10.0)
    emp = await _create_employee(sm, 1, "Zaposleni")
    await _create_employee_schedule(sm, emp.id, 0, "09:00", "17:00")
    await _create_schedule(sm, 1, 0, "09:00", "17:00")

    from src.config import Config, DatabaseConfig, BotConfig, ServiceItem, ScheduleItem
    from datetime import time
    cfg = type("Config", (), {"bot": type("BotConfig", (), {"owner_id": 1, "services": [], "schedule": [ScheduleItem(day_of_week=0, start_time="09:00", end_time="17:00")], "locations": {}, "booking_horizon_days": 14, "schedule": [ScheduleItem(day_of_week=0, start_time="09:00", end_time="17:00")]})(), "database": DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")})

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        user_data = {"selected_employee_id": None, "selected_location": None, "selected_service": type('obj', (object,), {'id': 1, 'name': 'Test', 'duration_minutes': 30, 'price': 10.0, 'buffer_minutes': 0})()}

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    from datetime import date, timedelta
    test_date = date.today()
    while test_date.weekday() != 0:  # Monday
        test_date += timedelta(days=1)

    slots = await _get_available_slots(cfg, test_date, mock_context)
    
    # Should have slots for a 30min service with 9am-5pm schedule
    assert len(slots) > 0
    assert all(isinstance(s, Slot) for s in slots)
    assert all(s.day == test_date for s in slots)


# ============================================================
# SLICE 7: _build_date_keyboard / _build_slot_keyboard / _build_employee_keyboard
# ============================================================

@pytest.mark.asyncio
async def test_build_date_keyboard(sm, db_cfg):
    """_build_date_keyboard creates date buttons."""
    from src.handlers.booking.keyboards import _build_date_keyboard
    from datetime import date, timedelta

    markup = _build_date_keyboard(days_ahead=7, has_employee=True, schedule=[])
    
    assert markup is not None
    assert len(markup.inline_keyboard) > 0


@pytest.mark.asyncio
async def test_build_slot_keyboard(sm, db_cfg):
    """_build_slot_keyboard creates slot buttons."""
    from src.handlers.booking.keyboards import _build_slot_keyboard
    from datetime import date, time
    from src.services.scheduler import Slot

    slots = [
        Slot(date.today(), time(9, 0), time(9, 30)),
        Slot(date.today(), time(9, 30), time(10, 0)),
    ]
    markup = _build_slot_keyboard(slots, has_employee=False, has_location=False)
    
    assert markup is not None
    assert len(markup.inline_keyboard) == 3  # Two slots + back + cancel = three rows


@pytest.mark.asyncio
async def test_build_employee_keyboard(sm, db_cfg):
    """_build_employee_keyboard creates employee buttons."""
    from src.handlers.booking.keyboards import _build_employee_keyboard
    from src.models.child import Employee

    employees = [
        type('obj', (object,), {'id': 1, 'name': 'Zaposleni 1'})(),
        type('obj', (object,), {'id': 2, 'name': 'Zaposleni 2'})(),
    ]
    markup = _build_employee_keyboard(employees)
    
    assert markup is not None
    assert len(markup.inline_keyboard) == 5  # Two employees + bilo ko + back + cancel = five rows


# ============================================================
# SLICE 8: handle_booking_callback - cancel
# ============================================================

@pytest.mark.asyncio
async def test_handle_booking_callback_cancel(sm, db_cfg):
    """handle_booking_callback with cancel action clears user_data."""
    from src.handlers.booking.booking_core import handle_booking_callback

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)

    from unittest.mock import AsyncMock, MagicMock
    from telegram import Update, CallbackQuery

    query = AsyncMock()
    query.data = "book_cancel"
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock()

    update = MagicMock()
    update.callback_query = query
    update.effective_user = MagicMock()
    update.effective_user.id = 123

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        user_data = {"selected_service": "test"}

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    await handle_booking_callback(update, mock_context)
    
    query.answer.assert_awaited_once()
    query.edit_message_text.assert_awaited_once_with("Zakazivanje otkazano.")
    assert "selected_service" not in mock_context.user_data  # Cleared by implementation


# ============================================================
# SLICE 11: handle_booking_callback - back to services
# ============================================================

@pytest.mark.asyncio
async def test_handle_booking_callback_back_to_services(sm, db_cfg):
    """handle_booking_callback with back to services resets flow."""
    from src.handlers.booking.booking_core import handle_booking_callback

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)

    from unittest.mock import AsyncMock, MagicMock, patch
    from telegram import Update, CallbackQuery

    query = AsyncMock()
    query.data = "book_back_services"
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock()

    update = MagicMock()
    update.callback_query = query
    update.effective_user = MagicMock()
    update.effective_user.id = 123

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        user_data = {"selected_service": "test", "selected_employee_id": 1}

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    with patch("src.handlers.booking.load_config", return_value=db_cfg), \
         patch("src.handlers.booking.booking_core.show_services_for_booking", new_callable=AsyncMock) as mock_show:
        await handle_booking_callback(update, mock_context)
        mock_show.assert_awaited_once()
        assert "selected_service" not in mock_context.user_data  # Cleared by implementation
        assert "selected_employee_id" not in mock_context.user_data


# ============================================================
# SLICE 12: _build_confirm_keyboard
# ============================================================

@pytest.mark.asyncio
async def test_build_confirm_keyboard(sm, db_cfg):
    """_build_confirm_keyboard creates confirm/cancel buttons."""
    from src.handlers.booking.keyboards import _build_confirm_keyboard

    markup = _build_confirm_keyboard()
    
    assert markup is not None
    assert len(markup.inline_keyboard) == 3  # Three rows: confirm + back + cancel
    assert len(markup.inline_keyboard[0]) == 1  # Potvrdi only in first row


# ============================================================
# SLICE 12: _generate_ics
# ============================================================

@pytest.mark.asyncio
async def test_generate_ics_generates_valid_ics(sm, db_cfg):
    """_generate_ics generates valid ICS content."""
    from src.handlers.booking import _generate_ics
    from src.services.scheduler import Slot
    from datetime import date, time

    ics = _generate_ics(
        slot=Slot(date.today(), time(10, 0), time(11, 0)),
        service_name="Test Usluga",
        location="Test Lokacija",
        client_name="Test Klijent",
    )

    assert "BEGIN:VCALENDAR" in ics
    assert "END:VCALENDAR" in ics
    assert "Test Usluga" in ics
    assert "Test Klijent" in ics


# ============================================================
# SLICE 13: Duplicate booking prevention
# ============================================================

@pytest.mark.asyncio
async def test_duplicate_booking_prevented(sm, db_cfg):
    """Duplicate booking for same slot is rejected."""
    from src.handlers.booking.booking_core import _confirm_booking

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    service = await _create_service(sm, 1, "Test", 30, 10.0)
    emp = await _create_employee(sm, 1, "Zaposleni")
    await _create_employee_schedule(sm, emp.id, 0, "09:00", "17:00")
    await _create_schedule(sm, 1, 0, "09:00", "17:00")

    from unittest.mock import AsyncMock, MagicMock, patch
    from telegram import Update, CallbackQuery

    query = AsyncMock()
    query.data = "book_confirm"
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock()

    update = MagicMock()
    update.callback_query = query
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.effective_user.full_name = "Test User"
    update.effective_chat = MagicMock()
    update.effective_chat.id = 123

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        user_data = {
            "selected_service": type('obj', (object,), {'id': 1, 'name': 'Test', 'price': 10.0})(),
            "selected_slot": type('obj', (object,), {'day': date.today(), 'start': time(10, 0), 'end': time(10, 30)})(),
            "selected_employee_id": 1,
        }
        bot = MagicMock()
        bot.send_document = AsyncMock()
        bot.send_message = AsyncMock()

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    with patch("src.handlers.booking.load_config", return_value=db_cfg):
        # First booking should succeed
        await _confirm_booking(update, mock_context)

        # Second booking for same slot should fail - re-setup user_data since first booking clears it
        mock_context.user_data = {
            "selected_service": type('obj', (object,), {'id': 1, 'name': 'Test', 'price': 10.0})(),
            "selected_slot": type('obj', (object,), {'day': date.today(), 'start': time(10, 0), 'end': time(10, 30)})(),
            "selected_employee_id": 1,
        }
        query.edit_message_text.reset_mock()
        await _confirm_booking(update, mock_context)

        query.edit_message_text.assert_awaited_once()
        call_args = query.edit_message_text.call_args
        # Check for duplicate booking error message
        assert "Već imate zakazan termin" in call_args[0][0] or "zauzet" in call_args[0][0].lower()


# ============================================================
# SLICE 13: Booking flow with employee selection
# ============================================================

@pytest.mark.asyncio
async def test_booking_flow_with_employee(sm, db_cfg):
    """Full booking flow: service -> employee -> date -> slot -> confirm."""
    from src.handlers.booking.booking_core import handle_booking_callback
    from datetime import date, time, timedelta

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    await _create_service(sm, 1, "Test Usluga", 30, 10.0)
    emp = await _create_employee(sm, 1, "Zaposleni")
    await _create_employee_schedule(sm, emp.id, 0, "09:00", "17:00")
    await _create_schedule(sm, 1, 0, "09:00", "17:00")

    from unittest.mock import AsyncMock, MagicMock, patch
    from telegram import Update, CallbackQuery

    query = AsyncMock()
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock()

    update = MagicMock()
    update.callback_query = query
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.effective_user.full_name = "Test User"
    update.effective_chat = MagicMock()
    update.effective_chat.id = 123

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        def __init__(self):
            self.user_data = {}
        bot = MagicMock()
        bot.send_document = AsyncMock()
        bot.send_message = AsyncMock()

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    with patch("src.handlers.booking.load_config", return_value=db_cfg), \
         patch("src.handlers.booking.booking_core.show_services_for_booking", new_callable=AsyncMock) as mock_show:
        
        # Step 1: Select service
        query.data = "svc:0"
        await handle_booking_callback(update, mock_context)
        assert "selected_service" in mock_context.user_data
        
        # Step 2: Select employee (bilo ko)
        query.data = "emp:any"
        await handle_booking_callback(update, mock_context)
        assert mock_context.user_data.get("selected_employee_id") == "any"
        
        # Step 3: Select date (next Monday)
        next_monday = date.today()
        while next_monday.weekday() != 0:
            next_monday += timedelta(days=1)
        query.data = f"date:{next_monday.isoformat()}"
        await handle_booking_callback(update, mock_context)
        assert "selected_date" in mock_context.user_data
        
        # Step 4: Select slot
        query.data = "slot:10:00:00"
        await handle_booking_callback(update, mock_context)
        assert "selected_slot" in mock_context.user_data
        
        # Step 5: Confirm
        query.data = "book_confirm"
        await handle_booking_callback(update, mock_context)
        # user_data is cleared after successful booking
        assert "selected_slot" not in mock_context.user_data


# ============================================================
# SLICE 14: Promo price resolution
# ============================================================

@pytest.mark.asyncio
async def test_resolve_promo_price(sm, db_cfg):
    """_resolve_promo_price returns promo price when active promotion exists."""
    from src.handlers.booking.booking_core import _resolve_promo_price
    from datetime import date, timedelta

    await _create_owner(sm, 1)
    await _create_bot_registry(sm, "test_bot", 1)
    service = await _create_service(sm, 1, "Test", 30, 100.0)

    # Create promotion
    from src.models.child import Promotion, PromotionService
    promo = Promotion(
        owner_id=1,
        title="Test Promo",
        description="Test",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=7),
        discount_type="percent",
        discount_value=20.0,
        is_active=True,
    )
    async with sm() as session:
        session.add(promo)
        await session.flush()
        session.add(PromotionService(promotion_id=promo.id, service_id=service.id))
        await session.commit()

    class MockContext:
        bot_data = {"_bot_id": "config", "_sessionmaker": None}
        user_data = {}

    mock_context = MockContext()
    mock_context.bot_data["_sessionmaker"] = sm

    from unittest.mock import patch
    with patch("src.handlers.booking.load_config", return_value=db_cfg):
        price = await _resolve_promo_price(mock_context, service, date.today())
        assert price == 80.0  # 100 * 0.8


# ============================================================
# SLICE 14: ICS generation
# ============================================================

@pytest.mark.asyncio
async def test_generate_ics_includes_all_fields(sm, db_cfg):
    """_generate_ics includes all required fields."""
    from src.handlers.booking import _generate_ics
    from src.services.scheduler import Slot
    from datetime import date, time

    slot = Slot(date(2024, 1, 15), time(10, 0), time(11, 0))
    ics = _generate_ics(
        slot=slot,
        service_name="Test Usluga",
        location="Test Lokacija",
        client_name="Test Klijent",
    )

    assert "BEGIN:VCALENDAR" in ics
    assert "END:VCALENDAR" in ics
    assert "UID:" in ics
    assert "DTSTART:" in ics
    assert "DTEND:" in ics
    assert "LOCATION:" in ics
    assert "Test Usluga" in ics
    assert "Test Klijent" in ics
    assert "Test Lokacija" in ics