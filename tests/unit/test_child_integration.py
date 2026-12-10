"""Integration tests for child bot handlers.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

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
from src.models.child import (  # noqa: E402
    Appointment,
    BotQuestion,
    Employee,
    Owner,
    Service,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Employee, Service, Appointment, BotQuestion]:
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
    for model in [Owner, Employee, Service, Appointment, BotQuestion]:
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


# ============================================================
# SLICE 1: _get_scope (pure function - no DB needed)
# ============================================================

@pytest.mark.asyncio
async def test_get_scope_unknown_when_user_none(sm, db_cfg):
    """_get_scope returns UNKNOWN when user is None."""
    from src.bot.child import _get_scope
    from src.services.auth import UserScope

    update = type('obj', (object,), {'effective_user': None})()
    scope = _get_scope(update, 123)
    assert scope == UserScope.UNKNOWN


@pytest.mark.asyncio
async def test_get_scope_owner_for_owner_id(sm, db_cfg):
    """_get_scope returns OWNER for matching owner_id."""
    from src.bot.child import _get_scope
    from src.services.auth import UserScope

    update = type('obj', (object,), {'effective_user': type('obj', (object,), {'id': 123})()})()
    scope = _get_scope(update, 123)
    assert scope == UserScope.OWNER


@pytest.mark.asyncio
async def test_get_scope_client_for_non_owner(sm, db_cfg):
    """_get_scope returns CLIENT for non-matching id."""
    from src.bot.child import _get_scope
    from src.services.auth import UserScope

    update = type('obj', (object,), {'effective_user': type('obj', (object,), {'id': 456})()})()
    scope = _get_scope(update, 123)
    assert scope == UserScope.CLIENT


# ============================================================
# SLICE 2: start handler
# ============================================================

@pytest.mark.asyncio
async def test_start_greets_owner(sm, db_cfg):
    """start handler greets owner with wizard button."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import start

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 12345, 'first_name': 'Owner'})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.bot.child.load_config", return_value=db_cfg), \
         patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
        await start(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args, kwargs = mock_update.message.reply_text.call_args
    assert "Ovaj bot vam pomaže" in args[0]
    keyboard = kwargs["reply_markup"]
    assert keyboard.inline_keyboard[0][0].text == "🚀 Počni podešavanje"
    assert keyboard.inline_keyboard[0][0].callback_data == "start_wizard"


@pytest.mark.asyncio
async def test_start_greets_client(sm, db_cfg):
    """start handler greets client with client menu."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import start

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 456, 'first_name': 'Client'})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.bot.child.load_config", return_value=db_cfg), \
         patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")):
        await start(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args, kwargs = mock_update.message.reply_text.call_args
    assert "Zakazati novi termin" in args[0]
    assert "Pregledati svoje buduće termine" in args[0]
    assert "Otkazati postojeći termin" in args[0]


@pytest.mark.asyncio
async def test_start_greets_employee(sm, db_cfg):
    """start handler greets employee with employee menu."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import start

    await _create_owner(sm, 12345)
    await _create_employee(sm, 12345, telegram_id=456, name="Employee")

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 456, 'first_name': 'Employee'})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.bot.child.load_config", return_value=db_cfg), \
         patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")):
        await start(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args, kwargs = mock_update.message.reply_text.call_args
    assert "zaposleni" in args[0]


@pytest.mark.asyncio
async def test_start_activates_employee_invite(sm, db_cfg):
    """start with invite code activates employee account."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import start

    await _create_owner(sm, 12345)
    emp = await _create_employee(sm, 12345, name="Employee")

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 456, 'first_name': 'NewEmployee'})()

    mock_context = MagicMock()
    mock_context.args = ["zaposleni_test123"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.bot.child.load_config", return_value=db_cfg), \
         patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")), \
         patch("src.bot.child.handlers.send_event_to_father", new=AsyncMock(return_value=True)):
        await start(mock_update, mock_context)

    async with sm() as session:
        result = await session.execute(select(Employee).where(Employee.id == emp.id))
        updated_emp = result.scalar_one()
        assert updated_emp.telegram_id == 456
        assert updated_emp.invite_code is None

    mock_update.message.reply_text.assert_awaited_once()


@pytest.mark.asyncio
async def test_start_sends_client_visit_event(sm, db_cfg):
    """start for client sends visit event to father."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import start

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 456, 'first_name': 'Client'})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    with patch("src.bot.child.load_config", return_value=db_cfg), \
         patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")), \
         patch("src.bot.child.handlers.send_event_to_father", new=AsyncMock(return_value=True)) as mock_ev:
        await start(mock_update, mock_context)

    mock_ev.assert_awaited_once()
    call = mock_ev.await_args
    assert call.args[1] == "client_visit"
    payload = call.args[2]
    assert payload["client_telegram_id"] == 456
    assert payload["client_name"] == "Client"


@pytest.mark.asyncio
async def test_start_does_not_resend_same_day(sm, db_cfg):
    """start doesn't resend visit event if already sent today."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import start

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = type('obj', (object,), {'id': 456, 'first_name': 'Client'})()

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {"_client_visit_date": date.today().isoformat()}

    with patch("src.bot.child.load_config", return_value=db_cfg), \
         patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")), \
         patch("src.bot.child.handlers.send_event_to_father", new=AsyncMock(return_value=True)) as mock_ev:
        await start(mock_update, mock_context)

    mock_ev.assert_not_awaited()


# ============================================================
# SLICE 3: show_services
# ============================================================

@pytest.mark.asyncio
async def test_show_services_without_services(sm, db_cfg):
    """show_services shows 'no services' when none exist."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import show_services

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config"}

    mock_cfg = MagicMock()
    mock_cfg.bot.services = []
    with patch("src.bot.child.load_config", return_value=mock_cfg):
        await show_services(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    text = mock_update.message.reply_text.call_args[0][0]
    assert "Trenutno nema dostupnih usluga." in text


@pytest.mark.asyncio
async def test_show_services_with_services(sm, db_cfg):
    """show_services lists services with prices."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import show_services

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config"}

    mock_cfg = MagicMock()
    svc1 = MagicMock()
    svc1.name = "Šišanje"
    svc1.duration_minutes = 30
    svc1.price = 15.0
    svc2 = MagicMock()
    svc2.name = "Brijanje"
    svc2.duration_minutes = 20
    svc2.price = 0.0
    mock_cfg.bot.services = [svc1, svc2]
    mock_cfg.bot.base_currency = "RSD"
    mock_cfg.bot.display_currency = "RSD"
    mock_cfg.bot.currency_rate = None
    mock_cfg.bot.language = "sr"
    with patch("src.bot.child.load_config", return_value=mock_cfg):
        await show_services(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    text = mock_update.message.reply_text.call_args[0][0]
    assert "Šišanje" in text
    assert "Brijanje" in text
    assert "15 RSD" in text


# ============================================================
# SLICE 4: show_owner_appointments
# ============================================================

@pytest.mark.asyncio
async def test_show_owner_appointments_no_sessionmaker(sm, db_cfg):
    """show_owner_appointments shows error when no sessionmaker."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import show_owner_appointments

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.effective_user = type('obj', (object,), {'id': 12345})()
    mock_update.message = AsyncMock()
    mock_context = MagicMock()
    mock_context.bot_data = {"_bot_id": "config", "_owner_db_id": 1}

    with patch("src.bot.child.load_config", return_value=db_cfg):
        await show_owner_appointments(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


# ============================================================
# SLICE 5: _on_startup / _on_shutdown / _setup_db
# ============================================================

@pytest.mark.asyncio
async def test_on_startup_success(sm, db_cfg):
    """_on_startup initializes app correctly."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import _on_startup

    app = MagicMock()
    app.bot_data = {"_bot_id": "test_bot"}

    mock_cfg = MagicMock()
    mock_cfg.database.db_schema = "public"
    mock_cfg.bot.locations = {}

    mock_owner = MagicMock()
    mock_owner.telegram_id = 999
    mock_owner.id = 42

    mock_engine = MagicMock()
    mock_conn = AsyncMock()
    mock_conn.run_sync = AsyncMock()
    mock_engine.begin.return_value.__aenter__.return_value = mock_conn

    mock_sm = MagicMock()
    mock_sm.return_value.__aenter__.return_value = AsyncMock()

    mock_task = MagicMock()

    with patch("src.bot.child.load_config", return_value=mock_cfg), \
         patch("src.database.get_engine", return_value=mock_engine), \
         patch("src.database.init_schema", AsyncMock()), \
         patch("src.bot.child.get_sessionmaker", return_value=mock_sm), \
         patch("src.bot.child.sync_config_to_db", AsyncMock(return_value=mock_owner)), \
         patch("src.services.registry_client.register_with_father", AsyncMock(return_value=True)), \
         patch("src.services.owner_settings.get_owner_is_worker", AsyncMock(return_value=True)), \
         patch("src.services.reminders.reminder_loop"), \
         patch("src.services.client_history.no_show_loop"), \
         patch("src.services.reporter.daily_report_loop"), \
         patch("src.bot.child.asyncio.create_task", return_value=mock_task):
        await _on_startup(app)

    assert app.bot_data["_sessionmaker"] is mock_sm
    assert app.bot_data["_owner_id"] == 999
    assert app.bot_data["_owner_db_id"] == 42
    assert app.bot_data["_owner_is_worker"] is True


@pytest.mark.asyncio
async def test_on_startup_no_owner(sm, db_cfg):
    """_on_startup handles missing owner gracefully."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child import _on_startup

    app = MagicMock()
    app.bot_data = {"_bot_id": "test_bot"}

    mock_cfg = MagicMock()
    mock_cfg.database.db_schema = "public"
    mock_cfg.bot.locations = {}

    mock_engine = MagicMock()
    mock_conn = AsyncMock()
    mock_conn.run_sync = AsyncMock()
    mock_engine.begin.return_value.__aenter__.return_value = mock_conn

    mock_sm = MagicMock()
    mock_sm.return_value.__aenter__.return_value = AsyncMock()
    mock_task = MagicMock()

    with patch("src.bot.child.load_config", return_value=mock_cfg), \
         patch("src.database.get_engine", return_value=mock_engine), \
         patch("src.database.init_schema", AsyncMock()), \
         patch("src.bot.child.get_sessionmaker", return_value=mock_sm), \
         patch("src.bot.child.sync_config_to_db", AsyncMock(return_value=None)), \
         patch("src.services.registry_client.register_with_father", AsyncMock()), \
         patch("src.services.reminders.reminder_loop"), \
         patch("src.services.client_history.no_show_loop"), \
         patch("src.services.reporter.daily_report_loop"), \
         patch("src.bot.child.asyncio.create_task", return_value=mock_task):
        await _on_startup(app)

    assert "_owner_id" not in app.bot_data
    assert "_owner_db_id" not in app.bot_data
    assert app.bot_data["_owner_is_worker"] is False


@pytest.mark.asyncio
async def test_on_shutdown_cancels_tasks(sm, db_cfg):
    """_on_shutdown cancels reminder tasks and closes DB."""
    from unittest.mock import AsyncMock, MagicMock, patch

    import src.bot.child as child_mod
    from src.bot.child import _on_shutdown

    mock_task1 = MagicMock()
    mock_task2 = MagicMock()
    child_mod._REMINDER_TASKS.clear()
    child_mod._REMINDER_TASKS.extend([mock_task1, mock_task2])

    app = MagicMock()
    with patch("src.database.close_all", AsyncMock()) as mock_close:
        await _on_shutdown(app)

    mock_task1.cancel.assert_called_once()
    mock_task2.cancel.assert_called_once()
    assert child_mod._REMINDER_TASKS == []
    mock_close.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_db_creates_missing_columns(sm, db_cfg):
    """_setup_db adds missing columns to tables."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child.startup import _setup_db

    cfg = MagicMock()
    cfg.database.db_schema = "public"

    mock_conn = AsyncMock()
    mock_conn.run_sync = AsyncMock()
    mock_conn.scalar = AsyncMock(return_value=None)
    mock_engine = MagicMock()
    mock_engine.begin.return_value.__aenter__.return_value = mock_conn

    mock_sm = MagicMock()

    with patch("src.database.get_engine", return_value=mock_engine), \
         patch("src.database.init_schema", AsyncMock()), \
         patch("src.bot.child.get_sessionmaker", return_value=mock_sm), \
         patch("src.bot.child.startup.drop_recurring_rule_appointment_id", AsyncMock()):
        result = await _setup_db(cfg)

    assert result is mock_sm
    stmts = [c.args[0].text for c in mock_conn.execute.await_args_list]
    assert any("imported_promotions" in s for s in stmts)
    assert any("imported_promotion_ids" in s for s in stmts)
    assert any("imported_service_ids" in s for s in stmts)


@pytest.mark.asyncio
async def test_setup_db_skips_existing_columns(sm, db_cfg):
    """_setup_db skips columns that already exist."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child.startup import _setup_db

    cfg = MagicMock()
    cfg.database.db_schema = "public"

    mock_conn = AsyncMock()
    mock_conn.run_sync = AsyncMock()
    mock_conn.scalar = AsyncMock(return_value=1)
    mock_engine = MagicMock()
    mock_engine.begin.return_value.__aenter__.return_value = mock_conn

    mock_sm = MagicMock()

    with patch("src.database.get_engine", return_value=mock_engine), \
         patch("src.database.init_schema", AsyncMock()), \
         patch("src.bot.child.get_sessionmaker", return_value=mock_sm), \
         patch("src.bot.child.startup.drop_recurring_rule_appointment_id", AsyncMock()):
        result = await _setup_db(cfg)

    assert result is mock_sm
    mock_conn.execute.assert_not_awaited()


# ============================================================
# SLICE 6: build_app
# ============================================================

@pytest.mark.asyncio
async def test_build_app_returns_application(sm, db_cfg):
    """build_app returns Application with handlers."""
    from unittest.mock import MagicMock, patch

    from telegram.ext import Application

    from src.bot.child import build_app

    mock_cfg = MagicMock()
    mock_cfg.bot.token = "fake:token"
    mock_cfg.bot.owner_id = 123
    mock_cfg.bot.services = []
    mock_cfg.bot.schedule = []
    mock_cfg.bot.locations = {}
    mock_cfg.database = MagicMock()
    mock_cfg.transport = MagicMock()
    mock_cfg.transport.enabled = False
    mock_cfg.transport.proxy_enabled = False
    mock_cfg.father = MagicMock()
    mock_cfg.father.api_url = "http://localhost:8001"

    with patch("src.bot.child.load_config", return_value=mock_cfg):
        app = build_app("test_bot")

    assert isinstance(app, Application)


@pytest.mark.asyncio
async def test_build_app_guidance_after_menu(sm, db_cfg):
    """build_app registers guidance handler after menu handler."""
    from unittest.mock import MagicMock, patch

    from telegram.ext import MessageHandler

    from src.bot.child import build_app

    mock_cfg = MagicMock()
    mock_cfg.bot.token = "fake:token"
    mock_cfg.bot.owner_id = 123
    mock_cfg.bot.services = []
    mock_cfg.bot.schedule = []
    mock_cfg.bot.locations = {}
    mock_cfg.database = MagicMock()
    mock_cfg.transport = MagicMock()
    mock_cfg.transport.enabled = False
    mock_cfg.transport.proxy_enabled = False
    mock_cfg.father = MagicMock()
    mock_cfg.father.api_url = "http://localhost:8001"

    with patch("src.bot.child.load_config", return_value=mock_cfg):
        app = build_app("test_bot")

    handlers = app.handlers.get(0, [])
    menu_idx = -1
    guidance_idx = -1
    for i, h in enumerate(handlers):
        if isinstance(h, MessageHandler):
            filts = str(h.filters)
            if "🛠 Usluge" in filts or "📅 Zakaži termin" in filts:
                menu_idx = i
            if "guidance" in str(h.callback) or "handle_guidance_text" in str(h.callback):
                guidance_idx = i
    assert menu_idx >= 0, "Menu handler not found"
    assert guidance_idx >= 0, "Guidance handler not found"
    assert guidance_idx > menu_idx, "Guidance handler should be after menu handler"


# ============================================================
# SLICE 7: _dispatch_document
# ============================================================

@pytest.mark.asyncio
async def test_dispatch_document_routes_appointments(sm, db_cfg):
    """_dispatch_document routes to appointments handler."""
    from unittest.mock import MagicMock, patch

    from src.bot.child.main import _dispatch_document

    mock_update = MagicMock()
    mock_update.effective_user = type('obj', (object,), {'id': 123})()
    mock_update.message = MagicMock()
    mock_update.message.document.file_name = "test.csv"

    mock_context = MagicMock()
    mock_context.user_data = {"_import_type": "appointments"}

    with patch("src.handlers.import_appointments.handle_import_appointment_file") as mock:
        await _dispatch_document(mock_update, mock_context)
    mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_dispatch_document_routes_employees(sm, db_cfg):
    """_dispatch_document routes to employees handler."""
    from unittest.mock import MagicMock, patch

    from src.bot.child.main import _dispatch_document

    mock_update = MagicMock()
    mock_update.effective_user = type('obj', (object,), {'id': 123})()
    mock_update.message = MagicMock()
    mock_update.message.document.file_name = "test.csv"

    mock_context = MagicMock()
    mock_context.user_data = {"_import_type": "employees"}

    with patch("src.handlers.bulk_import.handle_import_file") as mock:
        await _dispatch_document(mock_update, mock_context)
    mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_dispatch_document_defaults_to_employees(sm, db_cfg):
    """_dispatch_document defaults to employees when no type set."""
    from unittest.mock import MagicMock, patch

    from src.bot.child.main import _dispatch_document

    mock_update = MagicMock()
    mock_update.effective_user = type('obj', (object,), {'id': 123})()
    mock_update.message = MagicMock()
    mock_update.message.document.file_name = "test.csv"

    mock_context = MagicMock()
    mock_context.user_data = {}

    with patch("src.handlers.bulk_import.handle_import_file") as mock:
        await _dispatch_document(mock_update, mock_context)
    mock.assert_awaited_once()


# ============================================================
# SLICE 8: questions_loop / handle_bot_answer
# ============================================================

@pytest.mark.asyncio
async def test_questions_loop_sends_pending(sm, db_cfg):
    """questions_loop sends pending questions to owner."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child.startup import questions_loop

    await _create_owner(sm, 12345)

    async with sm() as session:
        q = BotQuestion(
            owner_id=1,
            question="Da li želite dodati zaposlene?",
            member_json='[{"telegram_id": 12345, "name": "Owner"}]',
            status="pending",
        )
        session.add(q)
        await session.commit()
        await session.refresh(q)

    app = MagicMock()
    app.bot_data = {"_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    app.bot = MagicMock()
    app.bot.send_message = AsyncMock()

    orig_sleep = asyncio.sleep
    sleep_called = False

    async def controlled_sleep(delay):
        nonlocal sleep_called
        if not sleep_called:
            sleep_called = True
            await orig_sleep(0)
        else:
            raise asyncio.CancelledError()

    with patch("src.bot.child.startup.asyncio.sleep", controlled_sleep), \
         patch("src.services.question_utils.is_quiet_hours", return_value=False):
        task = asyncio.create_task(questions_loop(app))
        await asyncio.wait([task])

    app.bot.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_handle_bot_answer(sm, db_cfg):
    """handle_bot_answer processes owner's answer to question."""
    from unittest.mock import AsyncMock, MagicMock

    from src.bot.child.startup import handle_bot_answer

    await _create_owner(sm, 12345)

    async with sm() as session:
        q = BotQuestion(
            owner_id=1,
            question="Da li želite dodati zaposlene?",
            member_json='[{"telegram_id": 12345, "name": "Owner"}]',
            status="asked",
        )
        session.add(q)
        await session.commit()
        await session.refresh(q)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.message.text = "Da, dodaj"
    mock_update.effective_user = type('obj', (object,), {'id': 12345})()

    mock_context = MagicMock()
    mock_context.bot_data = {"_sessionmaker": sm, "_owner_id": 12345, "_owner_db_id": 1}
    mock_context.user_data = {}

    result = await handle_bot_answer(mock_update, mock_context)

    assert result is True


@pytest.mark.asyncio
async def test_handle_bot_answer_routes_reply_target(sm, db_cfg):
    """handle_bot_answer routes reply to client when _reply_target set."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.bot.child.startup import handle_bot_answer

    await _create_owner(sm, 12345)

    async with sm() as session:
        q = BotQuestion(
            owner_id=1,
            question="Klijent pita...",
            member_json='[{"telegram_id": 555, "name": "Klijent"}]',
            status="asked",
            client_telegram_id=555,
        )
        session.add(q)
        await session.commit()
        await session.refresh(q)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.message.text = "Odgovor klijentu"
    mock_update.effective_user = type('obj', (object,), {'id': 12345})()

    mock_context = MagicMock()
    mock_context.bot_data = {
        "_sessionmaker": sm,
        "_owner_id": 12345,
        "_owner_db_id": 1,
        "_bot_id": "test-bot",
    }
    mock_context.user_data = {
        "_reply_target": {
            "question_id": q.id,
            "mode": "single",
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
        }
    }
    mock_context.bot = MagicMock()
    mock_context.bot.send_message = AsyncMock()

    with patch("src.services.registry_client.send_event_to_father", new=AsyncMock()):
        result = await handle_bot_answer(mock_update, mock_context)

    assert result is True
    mock_context.bot.send_message.assert_awaited_once()
    assert mock_context.bot.send_message.call_args.kwargs["chat_id"] == 555
    assert "_reply_target" not in mock_context.user_data


@pytest.mark.asyncio
async def test_handle_bot_answer_expired_target(sm, db_cfg):
    """handle_bot_answer ignores expired _reply_target."""
    from unittest.mock import AsyncMock, MagicMock

    from src.bot.child.startup import handle_bot_answer

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.message.text = "Bilo šta"
    mock_update.effective_user = type('obj', (object,), {'id': 12345})()

    mock_context = MagicMock()
    mock_context.bot_data = {
        "_sessionmaker": sm,
        "_owner_id": 12345,
        "_owner_db_id": 1,
        "_bot_id": "test-bot",
    }
    mock_context.user_data = {
        "_reply_target": {
            "question_id": 999,
            "mode": "single",
            "expires_at": datetime.now(timezone.utc) - timedelta(minutes=5),
        }
    }

    result = await handle_bot_answer(mock_update, mock_context)

    assert result is False
    assert "_reply_target" not in mock_context.user_data


# ============================================================
# SLICE 9: Keyboard consistency
# ============================================================

@pytest.mark.asyncio
async def test_menu_handlers_match_registry(sm, db_cfg):
    """All MENU_HANDLERS labels exist in registry keyboards."""
    from src.bot.child import MENU_HANDLERS
    from src.commands.registry import registry

    for lang in ("sr", "en"):
        for role in ("owner", "employee", "client"):
            for row in registry.build_menu(lang, role):
                for label in row:
                    assert label in MENU_HANDLERS, f"{label} ({lang}/{role}) missing"


# ============================================================
# SLICE 10: main function
# ============================================================

@pytest.mark.asyncio
async def test_main_with_explicit_bot_id(sm, db_cfg):
    """main builds app with explicit bot_id."""
    from unittest.mock import MagicMock, patch

    from src.bot.child import main

    mock_app = MagicMock()

    with patch("src.bot.child.build_app", return_value=mock_app) as mock_build, \
         patch("src.bot.child.logger"):
        main("my_bot")

    mock_build.assert_called_once_with("my_bot")
    mock_app.run_polling.assert_called_once_with(stop_signals=[])


@pytest.mark.asyncio
async def test_main_requires_bot_id(sm, db_cfg):
    """main raises SystemExit when no bot_id provided."""
    import sys
    from unittest.mock import MagicMock, patch

    import pytest

    from src.bot.child import main

    mock_app = MagicMock()

    with patch("src.bot.child.build_app", return_value=mock_app) as mock_build, \
         patch("src.bot.child.logger"), \
         patch.object(sys, "argv", ["script.py"]):
        with pytest.raises(SystemExit, match="Usage: python -m src.bot.child.main <bot_id>"):
            main()

    mock_build.assert_not_called()


# ============================================================
# SLICE 11: Health endpoint
# ============================================================

@pytest.mark.asyncio
async def test_health_replies_ok(sm, db_cfg):
    """health handler replies OK."""
    from unittest.mock import AsyncMock, MagicMock

    from src.bot.child.handlers import health

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_context = MagicMock()

    await health(mock_update, mock_context)
    mock_update.message.reply_text.assert_awaited_once_with("OK")
