"""Integration tests for onboarding service.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import time
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select

from src.models.base import Base
from src.models.child import Location, Owner, Schedule, Service
from src.config import Config, BotConfig

# STRIP ALL SCHEMAS AT MODULE LOAD TIME - before any model imports
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Service, Schedule, Location]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all child tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('child.'):
            Base.metadata.tables[key].schema = None
    for model in [Owner, Service, Schedule, Location]:
        if hasattr(model, '__table__'):
            model.__table__.schema = None


@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    """Bind sessionmaker to test database for modules that use get_sessionmaker."""
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)


# Helper functions
def _make_config(
    owner_id: int = 12345,
    services: list | None = None,
    schedule: list | None = None,
    locations: dict | None = None,
    timezone: str = "Europe/Belgrade",
    language: str = "sr",
):
    """Create a test Config object."""
    if services is None:
        services = []
    if schedule is None:
        schedule = []
    if locations is None:
        locations = {}

    return Config(
        bot=BotConfig(
            token_encrypted="test_token",
            owner_id=owner_id,
            timezone=timezone,
            language=language,
            services=services,
            schedule=schedule,
            locations=locations,
        )
    )


# ============================================================
# SLICE 1: sync_config_to_db
# ============================================================

@pytest.mark.asyncio
async def test_sync_config_to_db_creates_owner(sm):
    """sync_config_to_db creates Owner in database."""
    from src.services.onboarding import sync_config_to_db

    cfg = _make_config(owner_id=12345)
    async with sm() as session:
        owner = await sync_config_to_db(cfg, session)

    assert owner is not None
    assert owner.telegram_id == 12345
    assert owner.timezone == "Europe/Belgrade"
    assert owner.language == "sr"
    assert owner.name == "Owner 12345"
    assert owner.onboarding_complete is False  # Default


@pytest.mark.asyncio
async def test_sync_config_to_db_creates_services(sm):
    """sync_config_to_db creates Services from config."""
    from src.services.onboarding import sync_config_to_db

    services = [
        {"name": "Šišanje", "duration_minutes": 30, "price": 1500},
        {"name": "Brada", "duration_minutes": 15, "price": 1000},
    ]
    cfg = _make_config(owner_id=12345, services=services)

    async with sm() as session:
        owner = await sync_config_to_db(cfg, session)

    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner.id)
        )
        services_db = result.scalars().all()
        assert len(services_db) == 2
        names = {s.name for s in services_db}
        assert names == {"Šišanje", "Brada"}
        # Check prices and durations
        for s in services_db:
            if s.name == "Šišanje":
                assert s.duration_minutes == 30
                assert s.price == 1500
            elif s.name == "Brada":
                assert s.duration_minutes == 15
                assert s.price == 1000


@pytest.mark.asyncio
async def test_sync_config_to_db_creates_schedule(sm):
    """sync_config_to_db creates Schedule from config."""
    from src.services.onboarding import sync_config_to_db

    schedule = [
        {"day_of_week": 1, "start_time": "09:00", "end_time": "17:00"},
        {"day_of_week": 2, "start_time": "10:00", "end_time": "18:00"},
    ]
    cfg = _make_config(owner_id=12345, schedule=schedule)

    async with sm() as session:
        owner = await sync_config_to_db(cfg, session)

    async with sm() as session:
        result = await session.execute(
            select(Schedule).where(Schedule.owner_id == owner.id)
        )
        schedules = result.scalars().all()
        assert len(schedules) == 2
        for s in schedules:
            assert s.day_of_week in (1, 2)
            assert s.start_time in (time(9, 0), time(10, 0))
            assert s.end_time in (time(17, 0), time(18, 0))


@pytest.mark.asyncio
async def test_sync_config_to_db_skips_if_owner_exists(sm):
    """sync_config_to_db skips creation if owner already exists."""
    from src.services.onboarding import sync_config_to_db

    cfg = _make_config(owner_id=12345)

    async with sm() as session:
        owner1 = await sync_config_to_db(cfg, session)
        owner2 = await sync_config_to_db(cfg, session)

    assert owner1.id == owner2.id
    assert owner1.telegram_id == owner2.telegram_id


@pytest.mark.asyncio
async def test_sync_config_to_db_services_empty_by_default(sm):
    """sync_config_to_db creates no services if none in config."""
    from src.services.onboarding import sync_config_to_db

    cfg = _make_config(owner_id=999, services=[])

    async with sm() as session:
        owner = await sync_config_to_db(cfg, session)

    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner.id)
        )
        services = result.scalars().all()
        assert len(services) == 0


@pytest.mark.asyncio
async def test_sync_config_to_db_creates_locations(sm):
    """sync_config_to_db creates Locations from config."""
    from src.services.onboarding import sync_config_to_db

    locations = {
        "Salon": {"name": "Salon", "address": "Knez Mihailova 5"},
        "Studio": {"name": "Studio", "address": "Bulevar 10"},
    }
    cfg = _make_config(owner_id=12345, locations=locations)

    async with sm() as session:
        owner = await sync_config_to_db(cfg, session)

    async with sm() as session:
        result = await session.execute(
            select(Location).where(Location.owner_id == owner.id)
        )
        locations_db = result.scalars().all()
        assert len(locations_db) == 2
        names = {l.name for l in locations_db}
        assert names == {"Salon", "Studio"}


@pytest.mark.asyncio
async def test_sync_config_to_db_skips_duplicate_locations(sm):
    """sync_config_to_db updates address for existing location."""
    from src.services.onboarding import sync_config_to_db

    locations = {"Salon": {"name": "Salon", "address": "Adresa A"}}
    cfg = _make_config(owner_id=12345, locations=locations)

    async with sm() as session:
        owner = await sync_config_to_db(cfg, session)

    # Update location address
    locations_update = {"Salon": {"name": "Salon", "address": "Adresa B"}}
    cfg2 = _make_config(owner_id=12345, locations=locations_update)

    async with sm() as session:
        await sync_config_to_db(cfg2, session)

    async with sm() as session:
        result = await session.execute(
            select(Location).where(Location.owner_id == owner.id)
        )
        locations_db = result.scalars().all()
        assert len(locations_db) == 1
        assert locations_db[0].address == "Adresa B"


# ============================================================
# SLICE 2: is_onboarding_complete
# ============================================================

@pytest.mark.asyncio
async def test_is_onboarding_complete_true_when_flag_set(sm):
    """is_onboarding_complete returns True when flag is set."""
    from src.services.onboarding import is_onboarding_complete

    async with sm() as session:
        owner = Owner(
            telegram_id=12345,
            name="Test Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=True,
        )
        session.add(owner)
        await session.commit()

        result = await is_onboarding_complete(owner, session)
        assert result is True


@pytest.mark.asyncio
async def test_is_onboarding_complete_false_when_no_services_no_schedule(sm):
    """is_onboarding_complete returns False when no services and no schedule."""
    from src.services.onboarding import is_onboarding_complete

    async with sm() as session:
        owner = Owner(
            telegram_id=12345,
            name="Test Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.commit()

        result = await is_onboarding_complete(owner, session)
        assert result is False


@pytest.mark.asyncio
async def test_is_onboarding_complete_true_when_services_and_schedule_exist(sm):
    """is_onboarding_complete returns True when both services and schedule exist."""
    from src.services.onboarding import is_onboarding_complete

    async with sm() as session:
        owner = Owner(
            telegram_id=12345,
            name="Test Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.flush()

        service = Service(
            owner_id=owner.id,
            name="Test Service",
            duration_minutes=30,
            price=1000,
        )
        schedule = Schedule(
            owner_id=owner.id,
            day_of_week=0,
            start_time=time(9, 0),
            end_time=time(17, 0),
        )
        session.add_all([service, schedule])
        await session.commit()

        result = await is_onboarding_complete(owner, session)
        assert result is True


@pytest.mark.asyncio
async def test_is_onboarding_complete_false_when_only_service_exists(sm):
    """is_onboarding_complete returns False when only service exists (no schedule)."""
    from src.services.onboarding import is_onboarding_complete

    async with sm() as session:
        owner = Owner(
            telegram_id=12345,
            name="Test Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.flush()

        service = Service(
            owner_id=owner.id,
            name="Test Service",
            duration_minutes=30,
            price=1000,
        )
        session.add(service)
        await session.commit()

        result = await is_onboarding_complete(owner, session)
        assert result is False


@pytest.mark.asyncio
async def test_is_onboarding_complete_false_when_only_schedule_exists(sm):
    """is_onboarding_complete returns False when only schedule exists (no service)."""
    from src.services.onboarding import is_onboarding_complete

    async with sm() as session:
        owner = Owner(
            telegram_id=12345,
            name="Test Owner",
            timezone="Europe/Belgrade",
            language="sr",
            onboarding_complete=False,
        )
        session.add(owner)
        await session.flush()

        schedule = Schedule(
            owner_id=owner.id,
            day_of_week=0,
            start_time=time(9, 0),
            end_time=time(17, 0),
        )
        session.add(schedule)
        await session.commit()

        result = await is_onboarding_complete(owner, session)
        assert result is False


# ============================================================
# SLICE 3: _sync_services (internal function)
# ============================================================

@pytest.mark.asyncio
async def test_sync_services_adds_new_services(sm):
    """_sync_services adds new services from config."""
    from src.services.onboarding import _sync_services, sync_config_to_db

    # Initial sync with 2 services
    initial_cfg = _make_config(
        owner_id=12345,
        services=[
            {"name": "Service A", "duration_minutes": 30, "price": 1000},
            {"name": "Service B", "duration_minutes": 45, "price": 2000},
        ],
    )

    async with sm() as session:
        owner = await sync_config_to_db(initial_cfg, session)

    # Now sync additional services
    cfg = _make_config(
        owner_id=12345,
        services=[
            {"name": "Service C", "duration_minutes": 30, "price": 1000},
            {"name": "Service D", "duration_minutes": 45, "price": 2000},
        ],
    )

    from src.services.onboarding import _sync_services
    async with sm() as session:
        await _sync_services(cfg, session, owner)
        await session.commit()

    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner.id)
        )
        services = result.scalars().all()
        assert len(services) == 4  # 2 from initial sync + 2 new


@pytest.mark.asyncio
async def test_sync_services_skips_existing(sm):
    """_sync_services skips services that already exist."""
    from src.services.onboarding import _sync_services, sync_config_to_db

    async with sm() as session:
        owner = await sync_config_to_db(
            _make_config(owner_id=12345, services=[{"name": "Svc1", "duration_minutes": 30, "price": 100}]),
            session
        )

    cfg = _make_config(
        owner_id=12345,
        services=[{"name": "Svc1", "duration_minutes": 30, "price": 100}, {"name": "Svc2", "duration_minutes": 20, "price": 200}],
    )

    from src.services.onboarding import _sync_services
    async with sm() as session:
        await _sync_services(cfg, session, owner)
        await session.commit()

    async with sm() as session:
        result = await session.execute(
            select(Service).where(Service.owner_id == owner.id)
        )
        services = result.scalars().all()
        assert len(services) == 2  # Only Svc2 added


# ============================================================
# SLICE 4: _sync_schedules (internal function)
# ============================================================

@pytest.mark.asyncio
async def test_sync_schedules_adds_new_schedules(sm):
    """_sync_schedules adds new schedules from config."""
    from src.services.onboarding import _sync_schedules, sync_config_to_db

    async with sm() as session:
        owner = await sync_config_to_db(
            _make_config(owner_id=12345, schedule=[{"day_of_week": 0, "start_time": "09:00", "end_time": "17:00"}]),
            session
        )

    cfg = _make_config(
        owner_id=12345,
        schedule=[
            {"day_of_week": 1, "start_time": "09:00", "end_time": "17:00"},
            {"day_of_week": 2, "start_time": "10:00", "end_time": "18:00"},
        ],
    )

    from src.services.onboarding import _sync_schedules
    async with sm() as session:
        await _sync_schedules(cfg, session, owner)
        await session.commit()

    async with sm() as session:
        result = await session.execute(
            select(Schedule).where(Schedule.owner_id == owner.id)
        )
        schedules = result.scalars().all()
        assert len(schedules) == 3  # 1 from initial + 2 new


@pytest.mark.asyncio
async def test_sync_schedules_skips_existing(sm):
    """_sync_schedules skips schedules that already exist."""
    from src.services.onboarding import _sync_schedules, sync_config_to_db

    async with sm() as session:
        owner = await sync_config_to_db(
            _make_config(owner_id=12345, schedule=[{"day_of_week": 0, "start_time": "09:00", "end_time": "17:00"}]),
            session
        )

    cfg = _make_config(
        owner_id=12345,
        schedule=[
            {"day_of_week": 0, "start_time": "09:00", "end_time": "17:00"},
            {"day_of_week": 1, "start_time": "10:00", "end_time": "18:00"},
        ],
    )

    from src.services.onboarding import _sync_schedules
    async with sm() as session:
        await _sync_schedules(cfg, session, owner)
        await session.commit()

    async with sm() as session:
        result = await session.execute(
            select(Schedule).where(Schedule.owner_id == owner.id)
        )
        schedules = result.scalars().all()
        assert len(schedules) == 2  # Only new one added


# ============================================================
# SLICE 5: sync_locations_to_db / _sync_locations
# ============================================================

@pytest.mark.asyncio
async def test_sync_locations_to_db_adds_new_locations(sm):
    """sync_locations_to_db adds new locations from config."""
    from src.services.onboarding import sync_locations_to_db, sync_config_to_db

    async with sm() as session:
        owner = await sync_config_to_db(_make_config(owner_id=12345), session)

    cfg = _make_config(
        owner_id=12345,
        locations={"Location A": {"name": "Loc A", "address": "Addr A"}},
    )

    from src.services.onboarding import sync_locations_to_db
    async with sm() as session:
        await sync_locations_to_db(cfg, session, owner)
        await session.commit()

    async with sm() as session:
        result = await session.execute(
            select(Location).where(Location.owner_id == owner.id)
        )
        locations = result.scalars().all()
        assert len(locations) == 1
        assert locations[0].name == "Location A"
        assert locations[0].address == "Addr A"


@pytest.mark.asyncio
async def test_sync_locations_to_db_updates_existing(sm):
    """sync_locations_to_db updates address for existing location."""
    from src.services.onboarding import sync_locations_to_db, sync_config_to_db

    async with sm() as session:
        owner = await sync_config_to_db(_make_config(owner_id=12345), session)

    cfg = _make_config(
        owner_id=12345,
        locations={"Loc 1": {"name": "Loc 1", "address": "Old Addr"}},
    )

    from src.services.onboarding import sync_locations_to_db
    async with sm() as session:
        await sync_locations_to_db(cfg, session, owner)
        await session.commit()

    # Update address
    cfg2 = _make_config(
        owner_id=12345,
        locations={"Loc 1": {"name": "Loc 1", "address": "New Addr"}},
    )

    async with sm() as session:
        await sync_locations_to_db(cfg2, session, owner)
        await session.commit()

    async with sm() as session:
        result = await session.execute(
            select(Location).where(Location.owner_id == owner.id)
        )
        locations = result.scalars().all()
        assert len(locations) == 1
        assert locations[0].address == "New Addr"


# ============================================================
# SLICE 6: Model validation
# ============================================================

@pytest.mark.asyncio
async def test_owner_model_onboarding_complete_default(sm):
    """Owner model has onboarding_complete default False."""
    from src.models.child import Owner

    async with sm() as session:
        owner = Owner(
            telegram_id=12345,
            name="Test Owner",
            timezone="Europe/Belgrade",
            language="sr",
        )
        session.add(owner)
        await session.commit()
        await session.refresh(owner)

        assert owner.onboarding_complete is False
        assert owner.id is not None
        assert owner.telegram_id == 12345
        assert owner.timezone == "Europe/Belgrade"
        assert owner.language == "sr"
        assert owner.created_at is not None


# Import time at the bottom for the tests
from datetime import time