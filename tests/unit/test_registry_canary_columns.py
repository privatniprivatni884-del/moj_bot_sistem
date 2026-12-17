"""Tests for canary tracking columns on f_model_registry (SI-6/7-v1-4 §7.4).

Canary state must survive a process restart, so it is persisted rather than held
in memory: 5% traffic, at least 100 successful calls, 24 hour expiry.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import _engines, _sessionmakers
from src.models.father import ModelRegistryRow

CANARY_COLUMNS = (
    "canary_started_at",
    "canary_successful_calls",
    "canary_error_count",
    "canary_p99_ms",
    "canary_expires_at",
)


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base

    engine = create_async_engine(tmp_db_path, echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            # Only the table under test: a shared in-memory SQLite can already
            # hold unrelated tables from earlier tests in the session.
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(
                    sync_conn,
                    tables=[
                        t for t in Base.metadata.sorted_tables
                        if t.name == "f_model_registry"
                    ],
                )
            )
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        key = "sqlite+aiosqlite://|"
        _engines[key] = engine
        _sessionmakers[key] = _sm
        yield _sm
    finally:
        await engine.dispose()
        _engines.pop(key, None)
        _sessionmakers.pop(key, None)
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def db_cfg():
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return "sqlite+aiosqlite://"

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


class TestCanaryColumns:
    def test_registry_model_declares_canary_columns(self):
        for column in CANARY_COLUMNS:
            assert hasattr(ModelRegistryRow, column), f"missing {column}"

    def test_canary_columns_are_optional(self):
        """A route that has never been in canary has no canary values."""
        for column in CANARY_COLUMNS:
            assert getattr(ModelRegistryRow, column).property.columns[0].nullable is True

    async def test_canary_counters_round_trip(self, sm, db_cfg):
        started = datetime.now(timezone.utc)
        expires = started + timedelta(hours=24)

        async with sm() as session:
            row = ModelRegistryRow(
                model_name="canary-route",
                route_key="canary-route",
                lifecycle_state="canary",
                is_active=True,
                canary_started_at=started,
                canary_successful_calls=137,
                canary_error_count=2,
                canary_p99_ms=1234,
                canary_expires_at=expires,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            row_id = row.id

        async with sm() as session:
            found = (
                await session.execute(
                    select(ModelRegistryRow).where(ModelRegistryRow.id == row_id)
                )
            ).scalar_one()

        assert found.canary_successful_calls == 137
        assert found.canary_error_count == 2
        assert found.canary_p99_ms == 1234
        assert found.canary_expires_at is not None

    async def test_new_route_has_null_canary_state(self, sm, db_cfg):
        async with sm() as session:
            row = ModelRegistryRow(
                model_name="fresh-route",
                route_key="fresh-route",
                lifecycle_state="discovered",
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)

        assert row.canary_started_at is None
        assert row.canary_successful_calls is None
        assert row.canary_expires_at is None
