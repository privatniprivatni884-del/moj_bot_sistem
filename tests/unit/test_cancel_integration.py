"""Integration tests for cancellation handlers.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from src.models.base import Base
from unittest.mock import AsyncMock, MagicMock, patch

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
    Schedule,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Employee, EmployeeSchedule, Service, Appointment, Schedule]:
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
        cancel_deadline_min = 120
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
        booking_horizon_days = 14
        cancel_deadline_min = 120
        owner_id = 12345
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        cancel_deadline_min = 120
        owner_id = 12345
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        cancel_deadline_min = 120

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
    for model in [Owner, Employee, EmployeeSchedule, Service, Appointment, Schedule]:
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
            invite_code=str(uuid.uuid4())[:8] if telegram_id is None else None,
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


async def _create_schedule(sm, owner_id: int, day: int = 0, start: str = "09:00", end: str = "17:00"):
    """Create schedule for owner."""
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


async def _create_appointment(sm, owner_id: int, service_id: int, employee_id: int = None,
                              client_name: str = "Client", appointment_date: date = None,
                              start_time: time = None, end_time: time = None, status: str = "confirmed",
                              client_telegram_id: int = None):
    """Create appointment."""
    if appointment_date is None:
        appointment_date = date.today() + timedelta(days=2)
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
            status=status,
            cancellation_code=__import__("secrets").token_hex(16),
            client_telegram_id=client_telegram_id,
        )
        session.add(apt)
        await session.commit()
        await session.refresh(apt)
        return apt


# ============================================================
# SLICE 1: cmd_cancel
# ============================================================

@pytest.mark.asyncio
async def test_cmd_cancel_no_args_shows_help(sm, db_cfg):
    """cmd_cancel shows help when no args provided."""
    from src.handlers.cancel import cmd_cancel
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "/otkazi" in args


@pytest.mark.asyncio
async def test_cmd_cancel_no_database(sm, db_cfg):
    """cmd_cancel shows error when database unavailable."""
    from src.handlers.cancel import cmd_cancel
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["abc123"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    mock_context.user_data = {}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


@pytest.mark.asyncio
async def test_cmd_cancel_invalid_code(sm, db_cfg):
    """cmd_cancel rejects invalid code."""
    from src.handlers.cancel import cmd_cancel
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["invalid"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "nije ispravna" in args


@pytest.mark.asyncio
async def test_cmd_cancel_successful(sm, db_cfg):
    """cmd_cancel successfully cancels appointment."""
    from src.handlers.cancel import cmd_cancel
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    apt = await _create_appointment(sm, 1, 1, client_name="Test Klijent", appointment_date=date.today() + timedelta(days=30))

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = [apt.cancellation_code]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await cmd_cancel(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args = mock_update.message.reply_text.call_args[0][0]
    assert "otkazan" in args

    # Verify in database
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == apt.id))
        apt_db = result.scalar_one()
        assert apt_db.status == "cancelled"


# ============================================================
# SLICE 2: show_my_appointments
# ============================================================

@pytest.mark.asyncio
async def test_show_my_appointments_no_database(sm, db_cfg):
    """show_my_appointments shows error when database unavailable."""
    from src.handlers.cancel import show_my_appointments
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 123

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await show_my_appointments(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


@pytest.mark.asyncio
async def test_show_my_appointments_empty(sm, db_cfg):
    """show_my_appointments shows empty message when no appointments."""
    from src.handlers.cancel import show_my_appointments
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 123

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await show_my_appointments(mock_update, mock_context)

    from src.bot.child.ui_labels import close_markup
    mock_update.message.reply_text.assert_awaited_once_with("Nemate zakazanih termina.", reply_markup=close_markup())


@pytest.mark.asyncio
async def test_show_my_appointments_shows_list(sm, db_cfg):
    """show_my_appointments shows appointments list."""
    from src.handlers.cancel import show_my_appointments
    from src.bot.child.ui_labels import close_markup
    from telegram import InlineKeyboardMarkup
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    apt = await _create_appointment(sm, 1, 1, client_name="Test Klijent", appointment_date=date.today() + timedelta(days=30))

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 123

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await show_my_appointments(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    _, kwargs = mock_update.message.reply_text.call_args
    assert "reply_markup" in kwargs
    assert isinstance(kwargs["reply_markup"], InlineKeyboardMarkup)


# ============================================================
# SLICE 3: handle_my_apt_callback
# ============================================================

@pytest.mark.asyncio
async def test_handle_my_apt_callback_cancel(sm, db_cfg):
    """handle_my_apt_callback handles cancel action."""
    from src.handlers.cancel import handle_my_apt_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = "myapt:cancel"
    mock_update.callback_query.edit_message_text = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await handle_my_apt_callback(mock_update, mock_context)

    mock_update.callback_query.edit_message_text.assert_awaited_once_with("Otkazivanje otkazano.")


@pytest.mark.asyncio
async def test_handle_my_apt_callback_confirm(sm, db_cfg):
    """handle_my_apt_callback confirms cancellation."""
    from src.handlers.cancel import handle_my_apt_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    apt = await _create_appointment(sm, 1, 1, client_name="Test Klijent", appointment_date=date.today() + timedelta(days=30))

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = f"myapt:confirm:{apt.id}"
    mock_update.callback_query.edit_message_text = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await handle_my_apt_callback(mock_update, mock_context)

    # Verify in database
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == apt.id))
        apt_db = result.scalar_one()
        assert apt_db.status == "cancelled"
    mock_update.callback_query.edit_message_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_handle_my_apt_callback_deadline_passed(sm, db_cfg):
    """handle_my_apt_callback rejects when deadline passed."""
    from src.handlers.cancel import handle_my_apt_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    # Appointment in the past (deadline passed)
    apt = await _create_appointment(sm, 1, 1, client_name="Test Klijent",
                                     appointment_date=date.today(),
                                     start_time=time(10, 0), end_time=time(10, 30))

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = f"myapt:confirm:{apt.id}"
    mock_update.callback_query.edit_message_text = AsyncMock()
    mock_update.callback_query.answer = AsyncMock()

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await handle_my_apt_callback(mock_update, mock_context)

    # Should not cancel because deadline passed
    mock_update.callback_query.edit_message_text.assert_awaited_once()
    args = mock_update.callback_query.edit_message_text.call_args[0][0]
    assert "nije moguće" in args


# ============================================================
# SLICE 3: Employee notification on cancellation
# ============================================================

@pytest.mark.asyncio
async def test_notify_employee_cancelled(sm, db_cfg):
    """_notify_employee_cancelled sends message to employee."""
    from src.handlers.cancel import _notify_employee_cancelled
    from unittest.mock import AsyncMock, MagicMock

    await _create_owner(sm, 12345)
    emp = await _create_employee(sm, 1, telegram_id=999, name="Ana")
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    apt = await _create_appointment(sm, 1, 1, employee_id=emp.id, client_name="Marko")

    mock_context = MagicMock()
    mock_context.bot = MagicMock()
    mock_context.bot.send_message = AsyncMock()

    await _notify_employee_cancelled(mock_context, sm, apt)

    mock_context.bot.send_message.assert_awaited_once()
    _, kwargs = mock_context.bot.send_message.call_args
    assert kwargs["chat_id"] == 999
    assert "Marko" in kwargs["text"]
    assert "Otkazan termin" in kwargs["text"]


@pytest.mark.asyncio
async def test_notify_employee_skips_without_employee(sm, db_cfg):
    """_notify_employee_cancelled skips when no employee assigned."""
    from src.handlers.cancel import _notify_employee_cancelled
    from unittest.mock import AsyncMock, MagicMock

    await _create_owner(sm, 12345)
    apt = await _create_appointment(sm, 1, 1, client_name="Marko")  # No employee_id

    mock_context = MagicMock()
    mock_context.bot = MagicMock()
    mock_context.bot.send_message = AsyncMock()

    await _notify_employee_cancelled(mock_context, sm, apt)

    mock_context.bot.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_notify_employee_skips_without_telegram(sm, db_cfg):
    """_notify_employee_cancelled skips when employee has no telegram_id."""
    from src.handlers.cancel import _notify_employee_cancelled
    from unittest.mock import AsyncMock, MagicMock

    await _create_owner(sm, 12345)
    emp = await _create_employee(sm, 1, name="Ana", telegram_id=None)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    apt = await _create_appointment(sm, 1, 1, employee_id=emp.id, client_name="Marko")

    mock_context = MagicMock()
    mock_context.bot = MagicMock()
    mock_context.bot.send_message = AsyncMock()

    await _notify_employee_cancelled(mock_context, sm, apt)

    mock_context.bot.send_message.assert_not_awaited()


# ============================================================
# SLICE 4: Recurring appointments
# ============================================================

@pytest.mark.asyncio
async def test_recurring_appointment_scope_single(sm, db_cfg):
    """Cancelling recurring appointment with single scope cancels only that instance."""
    from src.handlers.cancel import handle_my_apt_callback
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    # Create recurring appointment
    apt = await _create_appointment(sm, 1, 1, client_name="Test Klijent", appointment_date=date.today() + timedelta(days=30))
    # Manually set recurring_rule_id
    async with sm() as session:
        apt.recurring_rule_id = 5
        await session.commit()

    class MockCallbackQuery:
        def __init__(self, data):
            self.data = data
            self.answer = AsyncMock()
            self.edit_message_text = AsyncMock()

    mock_update = MagicMock()
    mock_update.callback_query = MockCallbackQuery(f"myapt:recurring_scope:{apt.id}:single")

    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg):
        await handle_my_apt_callback(mock_update, mock_context)

    # Should cancel the appointment
    async with sm() as session:
        result = await session.execute(select(Appointment).where(Appointment.id == apt.id))
        apt_db = result.scalar_one()
        assert apt_db.status == "cancelled"


# ============================================================
# SLICE 5: Event emission on cancellation
# ============================================================

@pytest.mark.asyncio
async def test_cancel_emits_event(sm, db_cfg):
    """Cancellation emits appointment_cancelled event."""
    from src.handlers.cancel import cmd_cancel
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    service = await _create_service(sm, 1, "Šišanje", 30, 10.0)
    apt = await _create_appointment(sm, 1, 1, client_name="Test Klijent", appointment_date=date.today() + timedelta(days=30), client_telegram_id=12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.callback_query = None
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = [apt.cancellation_code]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.handlers.cancel.load_config", return_value=db_cfg), \
         patch("src.handlers.cancel.send_event_to_father", new_callable=AsyncMock) as mock_event:
        await cmd_cancel(mock_update, mock_context)

    mock_event.assert_awaited_once()
    args = mock_event.await_args[0]
    assert args[0] == "config"
    assert args[1] == "appointment_cancelled"
    payload = args[2]
    assert payload["appointment_id"] == 1
    assert payload["date"] == apt.appointment_date.isoformat()
    assert payload["time"] == apt.start_time.strftime("%H:%M")
    assert payload["client_telegram_id"] == 12345
    assert payload["client_name"] == "Test Klijent"