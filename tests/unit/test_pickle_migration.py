"""Test migracije pickle -> JSON."""
from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.models.base import Base
from src.models.persistence import PersistenceEntry
from src.services.serialization import json_loads


@pytest_asyncio.fixture
async def engine():
    """Kreira test engine sa svežom in-memory bazom."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        tables_no_schema = [t for t in Base.metadata.sorted_tables if not t.schema]
        if tables_no_schema:
            await conn.run_sync(Base.metadata.drop_all, tables=tables_no_schema)
            await conn.run_sync(Base.metadata.create_all, tables=tables_no_schema, checkfirst=True)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session(engine):
    # async_session = async_sessionmaker(engine, expire_on_commit=False)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        yield session


@pytest.mark.asyncio
async def test_migration_pickle_to_json(engine):
    """Test da migracija pickle -> JSON radi ispravno."""
    # Run migration (which adds test data and migrates it)
    from scripts.migrate_pickle_to_json import main as migrate_main
    await migrate_main(engine)

    # Verify migration
    from sqlalchemy import select

    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        rows = await session.execute(select(PersistenceEntry.key, PersistenceEntry.data))
        for key, data in rows.all():
            obj = json_loads(data)
            assert obj is not None
            if key == "user:123":
                assert obj.get("name") == "Test"
                assert obj.get("count") == 5
            elif key == "chat:456":
                assert obj.get("messages") == ["hello", "world"]
            elif key == "bot":
                assert obj.get("token") == "abc"


@pytest.mark.asyncio
async def test_migration_idempotent(engine):
    """Ponovo pokretanje migracije ne pravi duplikate."""
    from scripts.migrate_pickle_to_json import main as migrate_main
    await migrate_main(engine)
    await migrate_main(engine)

    # Broj redova se ne sme promeniti

    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        count = await session.execute(select(func.count()).select_from(PersistenceEntry))
        assert count.scalar_one() == 3


@pytest.mark.asyncio
async def test_migration_partial_failure(engine):
    """Jedan loš red ne sme da prekine sve."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        session.add(PersistenceEntry(key="bad:data", data=b"not pickle nor json"))
        await session.commit()

    from scripts.migrate_pickle_to_json import main as migrate_main
    await migrate_main(engine)  # ne sme da padne

    # Ostali redovi su migrirani
    from sqlalchemy import select

    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        rows = await session.execute(select(PersistenceEntry.key, PersistenceEntry.data))
        for key, data in rows.all():
            if key != "bad:data":
                obj = json_loads(data)
                assert obj is not None
