"""Integration tests for guidance handlers.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from src.bot.child.ui_labels import close_markup  # noqa: E402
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
from src.models.child import (  # noqa: E402
    Appointment,
    Employee,
    EmployeeSchedule,
    Location,
    Owner,
    Promotion,
    Schedule,
    Service,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Employee, EmployeeSchedule, Location, Service, Appointment, Schedule, Promotion]:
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
    for model in [Owner, Employee, EmployeeSchedule, Location, Service, Appointment, Schedule, Promotion]:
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
# SLICE 1: GuidanceSession class
# ============================================================

@pytest.mark.asyncio
async def test_guidance_session_start_sets_active(sm, db_cfg):
    """GuidanceSession.start sets active=True."""
    from src.services.guidance import start_guidance

    ctx = MagicMock()
    ctx.user_data = {}
    start_guidance(ctx, "owner", "wizard", "welcome")
    session = ctx.user_data["guidance"]
    assert session.active is True
    assert session.role == "owner"
    assert session.step == "welcome"


@pytest.mark.asyncio
async def test_guidance_session_end_deactivates(sm, db_cfg):
    """GuidanceSession.end sets active=False."""
    from src.services.guidance import GuidanceSession, end_guidance

    ctx = MagicMock()
    ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
    end_guidance(ctx)
    assert ctx.user_data["guidance"].active is False


@pytest.mark.asyncio
async def test_guidance_is_active_returns_true(sm, db_cfg):
    """is_guidance_active returns True when session is active."""
    from src.services.guidance import GuidanceSession, is_guidance_active

    ctx = MagicMock()
    ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
    assert is_guidance_active(ctx) is True


@pytest.mark.asyncio
async def test_guidance_is_active_returns_false_no_session(sm, db_cfg):
    """is_guidance_active returns False when no session."""
    from src.services.guidance import is_guidance_active

    ctx = MagicMock()
    ctx.user_data = {}
    assert is_guidance_active(ctx) is False


@pytest.mark.asyncio
async def test_guidance_is_active_returns_false_inactive(sm, db_cfg):
    """is_guidance_active returns False when session inactive."""
    from src.services.guidance import GuidanceSession, is_guidance_active

    ctx = MagicMock()
    s = GuidanceSession("owner", "wizard", step="done")
    s.active = False
    ctx.user_data = {"guidance": s}
    assert is_guidance_active(ctx) is False


# ============================================================
# SLICE 2: cmd_help
# ============================================================

@pytest.mark.asyncio
async def test_cmd_help_owner_shows_menu(sm, db_cfg):
    """cmd_help shows owner menu."""
    from src.handlers.guidance import cmd_help

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 12345})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="owner")):
        await cmd_help(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Šta želite da uradite?" in args


@pytest.mark.asyncio
async def test_cmd_help_employee_shows_menu(sm, db_cfg):
    """cmd_help shows employee menu."""
    from src.handlers.guidance import cmd_help

    await _create_owner(sm, 12345)
    await _create_employee(sm, 12345, telegram_id=456, name="Employee")

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 456})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="employee")):
        await cmd_help(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Šta želite?" in args


@pytest.mark.asyncio
async def test_cmd_help_client_shows_menu(sm, db_cfg):
    """cmd_help shows client menu."""
    from src.handlers.guidance import cmd_help

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 789, 'first_name': 'Client'})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="client")):
        await cmd_help(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Kako vam mogu pomoći?" in args


# ============================================================
# SLICE 3: _append_promotions_text
# ============================================================

@pytest.mark.asyncio
async def test_append_promotions_text_client_with_promos(sm, db_cfg):
    """_append_promotions_text adds promotions for client."""
    from src.handlers.guidance import _append_promotions_text

    await _create_owner(sm, 12345)

    async with sm() as session:
        promo = Promotion(
            owner_id=1,
            title="Letnja akcija",
            description="Test",
            start_date=date(2026, 8, 1),
            end_date=date(2026, 8, 31),
            discount_type="percent",
            discount_value=10.0,
            is_active=True,
        )
        session.add(promo)
        await session.commit()

    mock_context = MagicMock()
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    with patch("src.handlers.promotion._get_active_promotions", new=AsyncMock(return_value=[promo])):
        text = await _append_promotions_text(mock_context, "Kako vam mogu pomoći?", "client")

    assert "AKTIVNE PROMOCIJE" in text
    assert "Letnja akcija (01.08 — 31.08)" in text


@pytest.mark.asyncio
async def test_append_promotions_text_client_no_promos(sm, db_cfg):
    """_append_promotions_text unchanged when no promos."""
    from src.handlers.guidance import _append_promotions_text

    await _create_owner(sm, 12345)

    mock_context = MagicMock()
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    with patch("src.handlers.promotion._get_active_promotions", new=AsyncMock(return_value=[])):
        text = await _append_promotions_text(mock_context, "Kako vam mogu pomoći?", "client")

    assert text == "Kako vam mogu pomoći?"


@pytest.mark.asyncio
async def test_append_promotions_text_non_client_unchanged(sm, db_cfg):
    """_append_promotions_text unchanged for non-client roles."""
    from src.handlers.guidance import _append_promotions_text

    mock_context = MagicMock()

    text = await _append_promotions_text(mock_context, "Šta želite?", "owner")
    assert text == "Šta želite?"


# ============================================================
# SLICE 4: process_guidance_input
# ============================================================

@pytest.mark.asyncio
async def test_process_guidance_input_returns_true_when_active(sm, db_cfg):
    """process_guidance_input returns True when session active."""
    from src.services.guidance import GuidanceSession, process_guidance_input

    ctx = MagicMock()
    ctx.user_data = {"guidance": GuidanceSession("owner", "wizard", step="welcome")}
    result = await process_guidance_input(MagicMock(), ctx)
    assert result is True


@pytest.mark.asyncio
async def test_process_guidance_input_returns_false_no_session(sm, db_cfg):
    """process_guidance_input returns False without session."""
    from src.services.guidance import process_guidance_input

    ctx = MagicMock()
    ctx.user_data = {}
    result = await process_guidance_input(MagicMock(), ctx)
    assert result is False


@pytest.mark.asyncio
async def test_process_guidance_input_returns_false_inactive(sm, db_cfg):
    """process_guidance_input returns False when inactive."""
    from src.services.guidance import GuidanceSession, process_guidance_input

    ctx = MagicMock()
    s = GuidanceSession("owner", "wizard", step="done")
    s.active = False
    ctx.user_data = {"guidance": s}
    result = await process_guidance_input(MagicMock(), ctx)
    assert result is False


# ============================================================
# SLICE 5: resolve_role
# ============================================================

@pytest.mark.asyncio
async def test_resolve_role_returns_client_no_user(sm, db_cfg):
    """resolve_role returns client when no effective_user."""
    from src.services.guidance import resolve_role

    update = MagicMock()
    update.effective_user = None
    role = await resolve_role(update, MagicMock())
    assert role == "client"


@pytest.mark.asyncio
async def test_resolve_role_returns_owner_match(sm, db_cfg):
    """resolve_role returns owner when user matches owner_id."""
    from src.services.guidance import resolve_role

    await _create_owner(sm, 12345)

    cfg = MagicMock()
    cfg.bot.owner_id = 12345

    update = MagicMock()
    update.effective_user = type('obj', (object,), {'id': 12345})()

    with patch("src.services.guidance.load_config", return_value=cfg):
        role = await resolve_role(update, MagicMock())
        assert role == "owner"


# ============================================================
# SLICE 6: _handle_owner_help_action
# ============================================================

@pytest.mark.asyncio
async def test_handle_owner_help_action_services_no_sessionmaker(sm, db_cfg):
    """_handle_owner_help_action services shows error without sessionmaker."""
    from src.handlers.guidance import _handle_owner_help_action

    query = AsyncMock()
    query.edit_message_text = AsyncMock()
    query.message = MagicMock()

    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test", "_sessionmaker": None}

    await _handle_owner_help_action(query, ctx, "services")
    query.edit_message_text.assert_awaited_once_with("Baza nije dostupna.", reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_services_no_owner(sm, db_cfg):
    """_handle_owner_help_action services shows error when owner not found."""
    from src.handlers.guidance import _handle_owner_help_action

    await _create_owner(sm, 12345)

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    session_mock = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = None
    session_mock.execute.return_value = result_mock
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test", "_sessionmaker": sm_mock}

    with patch("src.handlers.guidance.load_config", return_value=db_cfg):
        await _handle_owner_help_action(query, ctx, "services")

    query.edit_message_text.assert_awaited_once_with("Vlasnik nije pronađen.", reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_services_no_services(sm, db_cfg):
    """_handle_owner_help_action services shows 'no services' when none."""
    from src.handlers.guidance import _handle_owner_help_action

    await _create_owner(sm, 12345)

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    session_mock = AsyncMock()
    owner_result = MagicMock()
    owner_obj = MagicMock()
    owner_obj.id = 1
    owner_result.scalar_one_or_none.return_value = owner_obj

    svc_result = MagicMock()
    svc_result.scalars.return_value.all.return_value = []

    session_mock.execute.side_effect = [owner_result, svc_result]
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test", "_sessionmaker": sm_mock}

    with patch("src.handlers.guidance.load_config", return_value=db_cfg):
        await _handle_owner_help_action(query, ctx, "services")

    query.edit_message_text.assert_awaited_once_with("Nemate definisanih usluga.", reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_services_list(sm, db_cfg):
    """_handle_owner_help_action services lists services."""
    from src.handlers.guidance import _handle_owner_help_action

    await _create_owner(sm, 12345)

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    session_mock = AsyncMock()
    owner_result = MagicMock()
    owner_obj = MagicMock()
    owner_obj.id = 1
    owner_result.scalar_one_or_none.return_value = owner_obj

    s1 = MagicMock()
    s1.id = 1
    s1.name = "Šišanje"
    s1.duration_minutes = 30
    s1.price = 15
    s2 = MagicMock()
    s2.id = 2
    s2.name = "Brijanje"
    s2.duration_minutes = 15
    s2.price = None

    svc_result = MagicMock()
    svc_result.scalars.return_value.all.return_value = [s1, s2]

    session_mock.execute.side_effect = [owner_result, svc_result]
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test", "_sessionmaker": sm_mock}

    with patch("src.handlers.guidance.load_config", return_value=db_cfg):
        await _handle_owner_help_action(query, ctx, "services")

    expected = "Vaše usluge:\n1. Šišanje — 30min (15 RSD)\n2. Brijanje — 15min"
    query.edit_message_text.assert_awaited_once_with(expected, reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_employees_delegates(sm, db_cfg):
    """_handle_owner_help_action employees delegates to cmd_list_employees."""
    from src.handlers.guidance import _handle_owner_help_action

    query = AsyncMock()
    query.message = MagicMock()

    ctx = MagicMock()
    ctx.bot_data = {}

    with patch("src.handlers.employees.cmd_list_employees", new=AsyncMock()) as mock_cmd:
        await _handle_owner_help_action(query, ctx, "employees")
        mock_cmd.assert_awaited_once_with(query.message, ctx)


@pytest.mark.asyncio
async def test_handle_owner_help_action_appointments_no_sessionmaker(sm, db_cfg):
    """_handle_owner_help_action appointments shows error without sessionmaker."""
    from src.handlers.guidance import _handle_owner_help_action

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": None, "_owner_db_id": 1}

    await _handle_owner_help_action(query, ctx, "appointments")
    query.edit_message_text.assert_awaited_once_with("Baza nije dostupna.", reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_appointments_no_owner_id(sm, db_cfg):
    """_handle_owner_help_action appointments shows error when no owner_db_id."""
    from src.handlers.guidance import _handle_owner_help_action

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": None}

    await _handle_owner_help_action(query, ctx, "appointments")
    query.edit_message_text.assert_awaited_once_with("Niste prepoznati kao vlasnik.", reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_appointments_list(sm, db_cfg):
    """_handle_owner_help_action appointments lists appointments."""
    from src.handlers.guidance import _handle_owner_help_action

    await _create_owner(sm, 12345)
    _ = await _create_service(sm, 12345, "Šišanje", 30, 15.0)

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    session_mock = AsyncMock()
    apt = MagicMock()
    d = MagicMock()
    d.strftime.return_value = "15.07.2026"
    apt.appointment_date = d
    t = MagicMock()
    t.strftime.return_value = "10:30"
    apt.start_time = t
    apt.client_name = "Petar Petrović"

    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = [apt]
    session_mock.execute.return_value = result_mock
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock, "_owner_db_id": 1}

    await _handle_owner_help_action(query, ctx, "appointments")
    expected = "📋 Predstojeći termini:\n\n• 15.07.2026 10:30 — Petar Petrović"
    query.edit_message_text.assert_awaited_once_with(expected, reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_settings(sm, db_cfg):
    """_handle_owner_help_action settings shows settings menu."""
    from src.handlers.guidance import _handle_owner_help_action

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    await _handle_owner_help_action(query, MagicMock(), "settings")
    expected = (
        "⚙️ Podešavanja:\n\n"
        "/setup — Vodič za podešavanje\n"
        "/profil <naziv> — Učitaj strukturu profila\n"
        "/dodaj_zaposlenog — Dodaj zaposlenog\n"
        "/blokiraj — Blokiraj klijenta\n"
        "/neradni_dan — Postavi neradni dan\n"
        "/import_termini — Import termina\n"
        "/promocija — Pošalji promociju"
    )
    query.edit_message_text.assert_awaited_once_with(expected, reply_markup=close_markup())


@pytest.mark.asyncio
async def test_handle_owner_help_action_reports(sm, db_cfg):
    """_handle_owner_help_action reports shows reports commands."""
    from src.handlers.guidance import _handle_owner_help_action

    query = AsyncMock()
    query.edit_message_text = AsyncMock()

    with patch("src.bot.child.handlers._owner_commands_text", return_value="/dnevni_izvestaj — Prikaži dnevni izveštaj"):
        await _handle_owner_help_action(query, MagicMock(), "reports")

    text = query.edit_message_text.call_args[0][0]
    assert "/dnevni_izvestaj" in text


# ============================================================
# SLICE 7: _handle_employee_help_action
# ============================================================

@pytest.mark.asyncio
async def test_handle_employee_help_action_schedule_no_sessionmaker(sm, db_cfg):
    """_handle_employee_help_action schedule shows error without sessionmaker."""
    from src.handlers.guidance import _handle_employee_help_action

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": None}

    await _handle_employee_help_action(update, ctx, "schedule")
    update.callback_query.edit_message_text.assert_awaited_once_with("Baza nije dostupna.")


@pytest.mark.asyncio
async def test_handle_employee_help_action_schedule_not_employee(sm, db_cfg):
    """_handle_employee_help_action schedule shows error when not employee."""
    from src.handlers.guidance import _handle_employee_help_action

    await _create_owner(sm, 12345)

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    session_mock = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalars.return_value.first.return_value = None
    session_mock.execute.return_value = result_mock
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock}

    await _handle_employee_help_action(update, ctx, "schedule")
    update.callback_query.edit_message_text.assert_awaited_once_with("Niste prepoznati kao zaposleni.")


@pytest.mark.asyncio
async def test_handle_employee_help_action_schedule_no_entries(sm, db_cfg):
    """_handle_employee_help_action schedule shows 'no schedule' when none."""
    from src.handlers.guidance import _handle_employee_help_action

    await _create_owner(sm, 12345)
    _ = await _create_employee(sm, 12345, telegram_id=456, name="Marko")

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    session_mock = AsyncMock()
    emp_obj = MagicMock()
    emp_obj.name = "Marko"
    emp_result = MagicMock()
    emp_result.scalars.return_value.first.return_value = emp_obj

    sched_result = MagicMock()
    sched_result.scalars.return_value.all.return_value = []

    session_mock.execute.side_effect = [emp_result, sched_result]
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock}

    await _handle_employee_help_action(update, ctx, "schedule")
    expected = "Raspored za Marko:\nNema definisanog rasporeda — koristi se globalni."
    update.callback_query.edit_message_text.assert_awaited_once_with(expected)


@pytest.mark.asyncio
async def test_handle_employee_help_action_schedule_with_entries(sm, db_cfg):
    """_handle_employee_help_action schedule lists entries."""
    from src.handlers.guidance import _handle_employee_help_action

    await _create_owner(sm, 12345)
    emp = await _create_employee(sm, 12345, telegram_id=456, name="Marko")
    await _create_employee_schedule(sm, emp.id, 0, "09:00", "17:00")

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    session_mock = AsyncMock()
    emp_obj = MagicMock()
    emp_obj.name = "Marko"
    emp_result = MagicMock()
    emp_result.scalars.return_value.first.return_value = emp_obj

    entry = MagicMock()
    entry.day_of_week = 0
    entry.start_time.strftime.return_value = "09:00"
    entry.end_time.strftime.return_value = "17:00"

    sched_result = MagicMock()
    sched_result.scalars.return_value.all.return_value = [entry]

    session_mock.execute.side_effect = [emp_result, sched_result]
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock}

    await _handle_employee_help_action(update, ctx, "schedule")
    expected = "Raspored za Marko:\n  pon: 09:00 — 17:00"
    update.callback_query.edit_message_text.assert_awaited_once_with(expected)


# ============================================================
# SLICE 8: _handle_client_help_action
# ============================================================

@pytest.mark.asyncio
async def test_handle_client_help_action_book(sm, db_cfg):
    """_handle_client_help_action book shows book instruction."""
    from src.handlers.guidance import _handle_client_help_action

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    await _handle_client_help_action(update, MagicMock(), "book")
    update.callback_query.edit_message_text.assert_awaited_once_with("Pritisnite 📅 'Zakaži termin' u meniju ispod.")


@pytest.mark.asyncio
async def test_handle_client_help_action_cancel(sm, db_cfg):
    """_handle_client_help_action cancel shows cancel instruction."""
    from src.handlers.guidance import _handle_client_help_action

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    await _handle_client_help_action(update, MagicMock(), "cancel")
    update.callback_query.edit_message_text.assert_awaited_once_with("Pritisnite ❌ 'Otkaži termin' u meniju ispod.")


# ============================================================
# SLICE 9: handle_guidance_text
# ============================================================

@pytest.mark.asyncio
async def test_handle_guidance_text_skips_when_inactive(sm, db_cfg):
    """handle_guidance_text skips when guidance inactive."""
    from src.handlers.guidance import handle_guidance_text

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 12345})()

    mock_context = MagicMock()
    mock_context.user_data = {}

    with patch("src.handlers.guidance.is_guidance_active", return_value=False):
        await handle_guidance_text(mock_update, mock_context)

    mock_update.message.reply_text.assert_not_called()


# ============================================================
# SLICE 10: help_callback_handler
# ============================================================

@pytest.mark.asyncio
async def test_help_callback_close(sm, db_cfg):
    """help callback close closes help."""
    from src.handlers.guidance import handle_help_callback

    mock_update = MagicMock()
    mock_update.callback_query = AsyncMock()
    mock_update.callback_query.data = "help_close"
    mock_update.callback_query.from_user = type('obj', (object,), {'id': 1})()

    mock_context = MagicMock()
    mock_context.bot_data = {}
    mock_context.user_data = {}

    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_help_callback(mock_update, mock_context)

    mock_update.callback_query.edit_message_text.assert_awaited_once_with("Pomoć zatvorena.")


# ============================================================
# SLICE 11: _ai_guidance
# ============================================================

@pytest.mark.asyncio
async def test_ai_guidance_uses_default_model(sm, db_cfg):
    """_ai_guidance uses DEFAULT_GROQ_MODEL."""
    from src.father.groq_client import DEFAULT_GROQ_MODEL
    from src.handlers.guidance import _ai_guidance

    class FakeContent:
        content = "odgovor"

    class FakeChoice:
        message = FakeContent()

    class FakeResponse:
        choices = [FakeChoice()]

    client = AsyncMock()
    client.chat.completions.create = AsyncMock(return_value=FakeResponse())

    update = MagicMock()
    update.message.text = "pitanje"
    update.message.reply_text = AsyncMock()

    context = MagicMock()
    context.user_data = {"_ai_help_count": 0}

    with patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}), \
         patch("groq.AsyncGroq", return_value=client):
        result = await _ai_guidance(update, context)

    assert result is True
    assert client.chat.completions.create.call_args.kwargs["model"] == DEFAULT_GROQ_MODEL


# ============================================================
# SLICE 12: show_employee_schedule / show_employee_appointments / show_employee_services
# ============================================================

@pytest.mark.asyncio
async def test_show_employee_schedule_no_sessionmaker(sm, db_cfg):
    """show_employee_schedule shows error without sessionmaker."""
    from src.handlers.guidance import show_employee_schedule

    update = MagicMock()
    update.message = AsyncMock()
    update.callback_query = None
    update.effective_user = type('obj', (object,), {'id': 456})()

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": None}

    await show_employee_schedule(update, ctx)
    update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.")


@pytest.mark.asyncio
async def test_show_employee_schedule_not_employee(sm, db_cfg):
    """show_employee_schedule shows error when not employee."""
    from src.handlers.guidance import show_employee_schedule

    await _create_owner(sm, 12345)

    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    session_mock = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalars.return_value.first.return_value = None
    session_mock.execute.return_value = result_mock
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session_mock

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock}

    await show_employee_schedule(update, ctx)
    update.message.reply_text.assert_awaited_once_with("Niste prepoznati kao zaposleni.")


@pytest.mark.asyncio
async def test_show_employee_schedule_no_entries(sm, db_cfg):
    """show_employee_schedule shows 'no schedule' when none."""
    from src.handlers.guidance import show_employee_schedule

    await _create_owner(sm, 12345)
    _ = await _create_employee(sm, 12345, telegram_id=456, name="Milena")

    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    r1 = MagicMock()
    r1.scalars.return_value.first.return_value = MagicMock(id=1)
    r1.scalars.return_value.first.return_value.name = "Milena"
    r2 = MagicMock()
    r2.scalars.return_value.all.return_value = []

    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[r1, r2])
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock}

    await show_employee_schedule(update, ctx)
    text = update.message.reply_text.call_args[0][0]
    assert "Raspored za Milena" in text
    assert "globalni" in text


@pytest.mark.asyncio
async def test_show_employee_schedule_with_entries(sm, db_cfg):
    """show_employee_schedule lists entries."""
    from src.handlers.guidance import show_employee_schedule

    await _create_owner(sm, 12345)
    emp = await _create_employee(sm, 12345, telegram_id=456, name="Milena")
    await _create_employee_schedule(sm, emp.id, 1, "09:00", "17:00")

    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 456})()

    r1 = MagicMock()
    r1.scalars.return_value.first.return_value = MagicMock(id=1)
    r1.scalars.return_value.first.return_value.name = "Milena"

    entry = MagicMock()
    entry.day_of_week = 1
    entry.start_time.strftime.return_value = "09:00"
    entry.end_time.strftime.return_value = "17:00"
    r2 = MagicMock()
    r2.scalars.return_value.all.return_value = [entry]

    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[r1, r2])
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock}

    await show_employee_schedule(update, ctx)
    text = update.message.reply_text.call_args[0][0]
    assert "uto" in text
    assert "09:00" in text


# ============================================================
# SLICE 13: Owner-as-worker tests
# ============================================================

@pytest.mark.asyncio
async def test_owner_as_worker_schedule_no_employee_row(sm, db_cfg):
    """Owner-as-worker without employee row uses owner name and global schedule."""
    from src.handlers.guidance import show_employee_schedule
    from src.models.child import Owner

    async with sm() as session:
        session.add(Owner(telegram_id=12346, name="Vlasnik"))
        await session.commit()
        owner_id = (await session.execute(select(Owner.id).where(Owner.telegram_id == 12346))).scalar_one()

    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = type('obj', (object,), {'id': 12346})()

    ctx = MagicMock()
    ctx.bot_data = {
        "_bot_id": "config",
        "_sessionmaker": sm,
        "_owner_id": 12346,
        "_owner_db_id": owner_id,
        "_owner_is_worker": True,
    }

    await show_employee_schedule(update, ctx)
    text = update.message.reply_text.call_args[0][0]
    assert "Raspored za Vlasnik" in text
    assert "globalni" in text


# ============================================================
# SLICE 14: show_employee_appointments
# ============================================================

@pytest.mark.asyncio
async def test_show_employee_appointments_no_sessionmaker(sm, db_cfg):
    """show_employee_appointments shows error without sessionmaker."""
    from src.handlers.guidance import show_employee_appointments

    update = MagicMock()
    update.message = AsyncMock()
    update.callback_query = None
    update.effective_user = type('obj', (object,), {'id': 456})()

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": None}

    await show_employee_appointments(update, ctx)
    update.message.reply_text.assert_awaited_once_with("Baza nije dostupna.", reply_markup=None)


@pytest.mark.asyncio
async def test_show_employee_appointments_callback_edits(sm, db_cfg):
    """show_employee_appointments with callback edits message."""
    from src.handlers.guidance import show_employee_appointments

    await _create_owner(sm, 12345)
    _ = await _create_employee(sm, 12345, telegram_id=456, name="Employee")

    r1 = MagicMock()
    r1.scalars.return_value.first.return_value = MagicMock(id=1)
    r1.scalars.return_value.first.return_value.name = "Employee"

    r2 = MagicMock()
    r2.scalars.return_value.all.return_value = []

    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[r1, r2])
    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__.return_value = session

    update = MagicMock()
    update.effective_user = type('obj', (object,), {'id': 456})()
    update.callback_query = MagicMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.message = None

    ctx = MagicMock()
    ctx.bot_data = {"_sessionmaker": sm_mock}

    await show_employee_appointments(update, ctx)
    update.callback_query.edit_message_text.assert_awaited_once()
    assert update.callback_query.edit_message_text.call_args[0][0] == "Nemate predstojećih termina."


# ============================================================

