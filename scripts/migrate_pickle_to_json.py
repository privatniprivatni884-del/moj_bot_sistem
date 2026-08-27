#!/usr/bin/env python3
"""Jednokratna migracija pickle -> JSON u persistence_entry tabeli (test version)."""
import asyncio
import pickle
import sys

sys.path.insert(0, "src")

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.models.base import Base
from src.models.persistence import PersistenceEntry
from src.services.serialization import json_dumps


async def main(engine=None):
    """Run migration. If engine is provided, use it; otherwise create a test engine."""
    if engine is None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        own_engine = True
    else:
        own_engine = False

    # Create only tables without schema

    # Re-import to avoid any shadowing issues

    # Create only tables without schema
    async with engine.begin() as conn:
        tables_no_schema = [t for t in Base.metadata.sorted_tables if not t.schema]
        if tables_no_schema:
            await conn.run_sync(Base.metadata.create_all, tables=tables_no_schema, checkfirst=True)

    sm = async_sessionmaker(engine, expire_on_commit=False)

    async with sm() as session:
        # Add test pickle data only if not already present
        for key, user_data in [
            ("user:123", {"name": "Test", "count": 5}),
            ("chat:456", {"messages": ["hello", "world"]}),
            ("bot", {"token": "abc", "config": {"key": "value"}}),
        ]:
            existing = await session.execute(
                select(PersistenceEntry).where(PersistenceEntry.key == key)
            )
            if not existing.scalar_one_or_none():
                session.add(PersistenceEntry(key=key, data=pickle.dumps(user_data)))

        await session.commit()

    # Now run migration


    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        rows = await session.execute(select(PersistenceEntry.key, PersistenceEntry.data))
        migrated = 0
        failed = 0
        for key, data in rows.all():
            try:
                # Check if data is already JSON (already migrated)
                if data.startswith(b"{") or data.startswith(b"["):
                    print(f"SKIP {key}: already JSON")
                    continue

                obj = pickle.loads(data)
                new_data = json_dumps(obj)
                await session.execute(
                    PersistenceEntry.__table__.update()
                    .where(PersistenceEntry.key == key)
                    .values(data=new_data)
                )
                await session.commit()
                print(f"OK: {key}")
                migrated += 1
            except Exception as e:
                print(f"SKIP {key}: {e}")
                failed += 1
        print(f"Migrated: {migrated}, Failed: {failed}")

    if own_engine:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
