"""Integration tests for owner_settings service.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

from src.models.base import Base
from src.models.child import Owner

# STRIP ALL SCHEMAS AT MODULE LOAD TIME - before any model imports
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Also strip from model __table__ objects (belt and suspenders)
if hasattr(Owner, '__table__'):
    Owner.__table__.schema = None


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all child tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('child.'):
            Base.metadata.tables[key].schema = None
    if hasattr(Owner, '__table__'):
        Owner.__table__.schema = None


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


# ============================================================
# SLICE 1: get_owner_is_worker
# ============================================================

@pytest.mark.asyncio
async def test_get_owner_is_worker_returns_true(sm):
    """get_owner_is_worker returns True when owner is worker."""
    from src.services.owner_settings import get_owner_is_worker

    await _create_owner(sm, 12345)

    async with sm() as session:
        owner = await session.get(Owner, 12345)
        owner.is_worker = True
        await session.commit()

    result = await get_owner_is_worker(sm, 12345)
    assert result is True


@pytest.mark.asyncio
async def test_get_owner_is_worker_returns_false(sm):
    """get_owner_is_worker returns False when owner is not worker."""
    from src.services.owner_settings import get_owner_is_worker

    await _create_owner(sm, 12345)
    # Default is_worker is False

    result = await get_owner_is_worker(sm, 12345)
    assert result is False


@pytest.mark.asyncio
async def test_get_owner_is_worker_returns_false_for_missing_owner(sm):
    """get_owner_is_worker returns False for non-existent owner."""
    from src.services.owner_settings import get_owner_is_worker

    result = await get_owner_is_worker(sm, 99999)
    assert result is False


# ============================================================
# SLICE 2: set_owner_is_worker
# ============================================================

@pytest.mark.asyncio
async def test_set_owner_is_worker_sets_true(sm):
    """set_owner_is_worker sets is_worker to True."""
    from src.services.owner_settings import set_owner_is_worker, get_owner_is_worker

    await _create_owner(sm, 12345)

    await set_owner_is_worker(sm, 12345, True)

    result = await get_owner_is_worker(sm, 12345)
    assert result is True

    # Verify in database
    async with sm() as session:
        owner = await session.get(Owner, 12345)
        assert owner.is_worker is True


@pytest.mark.asyncio
async def test_set_owner_is_worker_sets_false(sm):
    """set_owner_is_worker sets is_worker to False."""
    from src.services.owner_settings import set_owner_is_worker, get_owner_is_worker

    await _create_owner(sm, 12345)
    # Set to True first
    async with sm() as session:
        owner = await session.get(Owner, 12345)
        owner.is_worker = True
        await session.commit()

    await set_owner_is_worker(sm, 12345, False)

    result = await get_owner_is_worker(sm, 12345)
    assert result is False

    # Verify in database
    async with sm() as session:
        owner = await session.get(Owner, 12345)
        assert owner.is_worker is False


@pytest.mark.asyncio
async def test_set_owner_is_worker_noop_for_missing_owner(sm):
    """set_owner_is_worker does nothing for non-existent owner."""
    from src.services.owner_settings import set_owner_is_worker, get_owner_is_worker

    # Should not raise exception
    await set_owner_is_worker(sm, 99999, True)

    result = await get_owner_is_worker(sm, 99999)
    assert result is False


# ============================================================
# SLICE 3: Model validation
# ============================================================

@pytest.mark.asyncio
async def test_owner_is_worker_default_false(sm):
    """Owner model has is_worker default False."""
    from src.models.child import Owner

    async with sm() as session:
        owner = Owner(
            id=12345,
            telegram_id=12345,
            name="Test Owner",
            phone="+38160000000",
            email="test@test.com",
            business_name="Test Biz",
            timezone="Europe/Belgrade",
            language="sr",
            is_active=True,
            accepts_online_payment=False,
            onboarding_complete=True,
        )
        session.add(owner)
        await session.commit()
        await session.refresh(owner)

        assert owner.is_worker is False
        assert owner.id == 12345