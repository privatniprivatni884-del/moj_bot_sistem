from __future__ import annotations

from datetime import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from telegram import Update

from src.config import Config
from src.models.base import Base
from src.models.child import Location, Owner, Schedule, Service
from src.services.onboarding import sync_config_to_db


def _child_tables():
    names = {
        "owners",
        "services",
        "schedules",
        "locations",
        "schedule_overrides",
        "employees",
        "appointments",
        "client_history",
        "unmet_demands",
        "feature_requests",
        "blacklist",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with engine.begin() as conn:
        for table in _child_tables():
            await conn.run_sync(table.create)
    async with AsyncSession(engine) as s:
        yield s


@pytest.fixture
def sample_config():
    return Config(
        bot={
            "token_encrypted": "tok",
            "owner_id": 123,
            "timezone": "Europe/Belgrade",
            "language": "sr",
            "services": [
                {"name": "Šišanje", "duration_minutes": 30, "price": 15.0},
                {"name": "Brada", "duration_minutes": 15, "price": 10.0},
            ],
            "schedule": [
                {"day_of_week": 1, "start_time": "09:00", "end_time": "17:00"},
            ],
        },
    )


class TestSyncConfigToDb:
    async def test_creates_owner(self, session, sample_config):
        owner = await sync_config_to_db(sample_config, session)
        assert owner is not None
        assert owner.telegram_id == 123
        assert owner.timezone == "Europe/Belgrade"

    async def test_creates_services(self, session, sample_config):
        owner = await sync_config_to_db(sample_config, session)
        result = await session.execute(
            select(Service).where(Service.owner_id == owner.id),
        )
        services = result.scalars().all()
        assert len(services) == 2
        names = {s.name for s in services}
        assert names == {"Šišanje", "Brada"}

    async def test_creates_schedule(self, session, sample_config):
        owner = await sync_config_to_db(sample_config, session)
        result = await session.execute(
            select(Schedule).where(Schedule.owner_id == owner.id),
        )
        schedules = result.scalars().all()
        assert len(schedules) == 1
        assert schedules[0].day_of_week == 1
        assert schedules[0].start_time == time(9, 0)
        assert schedules[0].end_time == time(17, 0)

    async def test_skips_if_owner_exists(self, session, sample_config):
        owner1 = await sync_config_to_db(sample_config, session)
        owner2 = await sync_config_to_db(sample_config, session)
        assert owner1.id == owner2.id

    async def test_services_empty_by_default(self, session):
        cfg = Config(bot={"token_encrypted": "tok", "owner_id": 999})
        owner = await sync_config_to_db(cfg, session)
        result = await session.execute(
            select(Service).where(Service.owner_id == owner.id),
        )
        assert result.scalars().all() == []

    async def test_creates_locations(self, session, sample_config):
        cfg = Config(
            bot={
                **sample_config.bot.model_dump(),
                "locations": {"Salon": {"name": "Salon", "address": "Knez Mihailova 5"}},
            }
        )
        owner = await sync_config_to_db(cfg, session)
        result = await session.execute(
            select(Location).where(Location.owner_id == owner.id),
        )
        locations = result.scalars().all()
        assert len(locations) == 1
        assert locations[0].name == "Salon"
        assert locations[0].address == "Knez Mihailova 5"

    async def test_skips_duplicate_locations(self, session, sample_config):
        cfg = Config(
            bot={
                **sample_config.bot.model_dump(),
                "locations": {"Salon": {"name": "Salon", "address": "A"}},
            }
        )
        owner1 = await sync_config_to_db(cfg, session)
        cfg2 = Config(
            bot={
                **sample_config.bot.model_dump(),
                "locations": {"Salon": {"name": "Salon", "address": "B"}},
            }
        )
        await sync_config_to_db(cfg2, session)
        result = await session.execute(
            select(Location).where(Location.owner_id == owner1.id),
        )
        locations = result.scalars().all()
        assert len(locations) == 1
        assert locations[0].address == "B"


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock(spec=Update)
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None, "_owner_db_id": 1}
    ctx.user_data = {}
    return ctx


class TestMaybeStartOnboarding:
    @patch("src.handlers.guidance_owner.start_owner_wizard")
    async def test_starts_wizard_when_no_services(self, mock_wizard, mock_update, mock_context):
        session = AsyncMock()
        session.__aenter__.return_value = session

        # Mock Owner lookup (first call) -> owner with flag=False
        owner_mock = MagicMock()
        owner_mock.onboarding_complete = False
        owner_mock.id = 1

        # Sequence: 1) get owner, 2) check services (None), 3) check schedule (None)
        results = [
            MagicMock(scalar_one_or_none=MagicMock(return_value=owner_mock)),  # get owner
            MagicMock(scalar_one_or_none=MagicMock(return_value=None)),  # no services
            MagicMock(scalar_one_or_none=MagicMock(return_value=None)),  # no schedule
        ]
        call_count = 0
        async def execute_side_effect(*args, **kwargs):
            nonlocal call_count
            res = results[call_count]
            call_count += 1
            return res

        session.execute = AsyncMock(side_effect=execute_side_effect)
        session.__aenter__.return_value = session
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_owner_db_id"] = 1

        from src.bot.child import _maybe_start_onboarding

        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_awaited_once_with(mock_update, mock_context)

    @patch("src.handlers.guidance_owner.start_owner_wizard")
    async def test_skips_wizard_when_services_exist(self, mock_wizard, mock_update, mock_context):
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = MagicMock()  # Has services
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.bot.child import _maybe_start_onboarding

        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_not_awaited()

    @patch("src.handlers.guidance_owner.start_owner_wizard")
    async def test_skips_when_no_sessionmaker(self, mock_wizard, mock_update, mock_context):
        mock_context.bot_data["_sessionmaker"] = None

        from src.bot.child import _maybe_start_onboarding

        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_not_awaited()

    @patch("src.handlers.guidance_owner.start_owner_wizard")
    async def test_skips_when_no_owner_db_id(self, mock_wizard, mock_update, mock_context):
        mock_context.bot_data["_owner_db_id"] = None

        from src.bot.child import _maybe_start_onboarding

        await _maybe_start_onboarding(mock_update, mock_context)

        mock_wizard.assert_not_awaited()

# F5-8: Owner.onboarding_complete column + migration test
@pytest.mark.asyncio
async def test_migration_sets_flag_for_complete_owners(session: AsyncSession):
    """Auto-migracija postavlja True za ownera sa uslugama + radnim vremenom."""
    owner = Owner(
        telegram_id=111,
        name="Test Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,  # default
    )
    session.add(owner)
    await session.flush()

    # Dodaj uslugu i radno vreme
    svc = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30, price=1000)
    from datetime import time
    sch = Schedule(owner_id=owner.id, day_of_week=0, start_time=time(9, 0), end_time=time(17, 0))
    session.add_all([svc, sch])
    await session.commit()

    # Simuliraj migraciju logiku: owner sa uslugama+schedule -> flag=True
    from src.services.onboarding import is_onboarding_complete

    result = await session.execute(
        select(Owner).where(Owner.telegram_id == 111)
    )
    owner_db = result.scalar_one()

    # Pre migracije: flag False; posle migracije (upgrade) bi trebao biti True
    assert await is_onboarding_complete(owner_db, session) is True

# F5-8 Task 2: Wizard completion sets flag + config sync
@pytest.mark.asyncio
async def test_wizard_sets_onboarding_complete_flag(session: AsyncSession, monkeypatch):
    """_wizard_done postavlja flag u DB i config.toml."""
    from pathlib import Path

    import toml

    from src.config import BotConfig, Config
    from src.handlers.guidance_owner import _wizard_done

    # Setup: owner bez flag-a
    owner = Owner(
        telegram_id=222,
        name="Wizard Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,
    )
    session.add(owner)
    await session.commit()

    # Mock context sa guidance session
    class MockUpdate:
        class Message:
            async def reply_text(self, text, **kwargs):
                pass
        message = Message()

    class MockContext:
        user_data = {"guidance": type("G", (), {"active": True, "flow": "wizard"})()}
        bot_data = {"_sessionmaker": lambda: session, "_bot_id": "config"}
        args = []

    # Temp config fajl - use the actual config path the function will write to
    config_path = Path("config/config.toml")
    # Backup original
    original_content = config_path.read_text()
    # Write minimal config for test
    toml.dump({"bot": {"owner_id": 222, "services": [], "schedule": []}}, open(config_path, "w"))

    # Create a mock config with owner_id=222
    mock_config = Config(
        bot=BotConfig(
            token_encrypted="test",
            owner_id=222,
            timezone="Europe/Belgrade",
            language="sr",
            services=[],
            schedule=[],
        )
    )

    try:
        monkeypatch.setattr("src.handlers.guidance_owner.load_config", lambda x: mock_config)
        # atomic_toml_write will write to config_path passed to it
        monkeypatch.setattr("src.profile_loader.atomic_toml_write", lambda p, d: toml.dump(d, open(p, "w")))

        # Pozovi _wizard_done (mock update/context)
        await _wizard_done(MockUpdate(), MockContext())

        # Proveri flag u DB
        result = await session.execute(select(Owner).where(Owner.telegram_id == 222))
        owner_db = result.scalar_one()
        assert owner_db.onboarding_complete is True

        # Proveri config.toml (the actual file the function writes to)
        cfg_data = toml.load(config_path)
        assert cfg_data.get("owner", {}).get("onboarding_complete") is True
    finally:
        # Restore original
        config_path.write_text(original_content)


@pytest.mark.asyncio
# F5-8 Task 3: _maybe_start_onboarding logic
@pytest.mark.asyncio
async def test_maybe_start_respects_flag(mock_update, mock_context, monkeypatch):
    """Flag True -> ne pokreće wizard."""
    from src.bot.child.handlers import _maybe_start_onboarding

    owner = Owner(
        telegram_id=333,
        name="Flag Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=True,  # VEC ZAVRSEN
    )

    # Mock session that returns owner with flag=True
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalar_one_or_none.return_value = owner
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)
    mock_context.bot_data["_sessionmaker"] = sm
    mock_context.bot_data["_owner_db_id"] = owner.id

    wizard_called = False
    async def mock_start_wizard(update, context):
        nonlocal wizard_called
        wizard_called = True

    monkeypatch.setattr("src.handlers.guidance_owner.start_owner_wizard", mock_start_wizard)

    await _maybe_start_onboarding(mock_update, mock_context)
    assert wizard_called is False  # Ne smije pozvati wizard


@pytest.mark.asyncio
async def test_maybe_start_implicit_fallback(mock_update, mock_context, monkeypatch):
    """Flag False ALI ima usluge+radno vreme -> postavi flag, ne pokreće wizard."""
    from src.bot.child.handlers import _maybe_start_onboarding

    owner = Owner(
        id=1,
        telegram_id=444,
        name="Implicit Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,
    )

    # Mock session that returns owner with flag=False, then services+schedule exist
    session = AsyncMock()
    session.__aenter__.return_value = session

    # First call: get owner
    # Second call: check services
    # Third call: check schedule
    # Fourth call: update owner flag
    results = [
        MagicMock(scalar_one_or_none=MagicMock(return_value=owner)),  # get owner
        MagicMock(scalar_one_or_none=MagicMock(return_value=MagicMock())),  # has service
        MagicMock(scalar_one_or_none=MagicMock(return_value=MagicMock())),  # has schedule
        MagicMock(),  # update commit
    ]
    call_count = 0
    async def execute_side_effect(*args, **kwargs):
        nonlocal call_count
        res = results[call_count]
        call_count += 1
        return res

    session.execute = AsyncMock(side_effect=execute_side_effect)
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)
    mock_context.bot_data["_sessionmaker"] = sm
    mock_context.bot_data["_owner_db_id"] = owner.id

    wizard_called = False
    async def mock_start_wizard(update, context):
        nonlocal wizard_called
        wizard_called = True

    monkeypatch.setattr("src.handlers.guidance_owner.start_owner_wizard", mock_start_wizard)

    await _maybe_start_onboarding(mock_update, mock_context)
    assert wizard_called is False

    # Verify owner.onboarding_complete was set to True
    assert owner.onboarding_complete is True


@pytest.mark.asyncio
async def test_welcome_button_callback(session, monkeypatch):
    """Klik na 'Počni podešavanje' pokreće wizard."""
    from src.bot.child.handlers import on_start_wizard_click

    owner = Owner(
        telegram_id=555,
        name="Welcome Owner",
        timezone="Europe/Belgrade",
        language="sr",
        onboarding_complete=False,
    )
    session.add(owner)
    await session.commit()

    wizard_called = False
    async def mock_start_wizard(update, context):
        nonlocal wizard_called
        wizard_called = True

    monkeypatch.setattr("src.handlers.guidance_owner.start_owner_wizard", mock_start_wizard)

    class MockQuery:
        data = "start_wizard"
        class FromUser:
            id = 555
        from_user = FromUser()
        async def answer(self):
            pass
        class Message:
            async def reply_text(self, text, **kwargs):
                pass
        message = Message()

    class MockUpdate:
        callback_query = MockQuery()
    class MockContext:
        user_data = {}
        bot_data = {"_sessionmaker": lambda: session, "_bot_id": "config"}
        args = []

    await on_start_wizard_click(MockUpdate(), MockContext())
    assert wizard_called is True


@pytest.mark.asyncio


# F5-8 Task 5: Employee/Client Welcome
@pytest.mark.asyncio
async def test_employee_welcome(session, monkeypatch):
    """Zaposleni dobija welcome poruku + meni."""
    from src.bot.child.handlers import start
    from src.models.child import Employee

    emp = Employee(
        owner_id=1,
        name="Marko",
        telegram_id=666,
    )
    session.add(emp)
    await session.commit()

    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": 666, "first_name": "Marko"})()

    class MockContext:
        user_data = {}
        bot_data = {"_sessionmaker": lambda: session, "_owner_db_id": 1}
        args = []

    monkeypatch.setattr("src.services.guidance.resolve_role", lambda u, c: "employee")
    await start(MockUpdate(), MockContext())

    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Marko" in sent
    assert "zaposleni" in sent.lower()
    assert "termine" in sent.lower()


@pytest.mark.asyncio
async def test_client_welcome(session, monkeypatch):
    """Klijent dobija welcome poruku + meni + promotions."""
    from src.bot.child.handlers import start

    class MockUpdate:
        class Message:
            def __init__(self):
                self.sent_text = None
            async def reply_text(self, text, **kwargs):
                self.sent_text = text
        message = Message()
        effective_user = type("U", (), {"id": 777, "first_name": "Ana"})()

    class MockContext:
        user_data = {}
        bot_data = {"_sessionmaker": lambda: session, "_owner_db_id": 1}
        args = []

    # Mock _append_promotions_text
    async def mock_append(ctx, text, role):
        return text + "\n[PROMOCIJE]"
    monkeypatch.setattr("src.handlers.guidance._append_promotions_text", mock_append)

    monkeypatch.setattr("src.services.guidance.resolve_role", lambda u, c: "client")
    await start(MockUpdate(), MockContext())

    sent = MockUpdate().message.sent_text
    assert "Dobrodošli Ana" in sent
    assert "zakazati" in sent.lower()
    assert "PROMOCIJE" in sent
