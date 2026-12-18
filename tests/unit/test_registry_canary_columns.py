"""Tests for canary tracking columns on f_model_registry (SI-6/7-v1-4 §7.4).

Canary state must survive a process restart, so it is persisted rather than held
in memory: 5% traffic, at least 100 successful calls, 24 hour expiry.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select, update

from src.config import DatabaseConfig
from src.database import _engines, _sessionmakers
from src.father.selfimprove.golden_set_metadata import (
    create_golden_set_version,
)
from src.father.selfimprove.promotion_pipeline import (
    PromotionPipeline,
)
from src.models.father import ModelRegistryRow

CANARY_COLUMNS = (
    "canary_started_at",
    "canary_successful_calls",
    "canary_error_count",
    "canary_p99_ms",
    "canary_expires_at",
)


GOLDEN_SET_NAME = "booking_v1"
GOLDEN_SET_VERSION = "1.0.0"

CASE_SET = {
    "name": "booking_v1",
    "template": "frizer",
    "intent": "booking",
    "cases": [
        {"input": "zutra u 10", "expected_intent": "booking", "expected_quality": "high"},
    ],
}

CASE_SET_TAMPERED = {
    **CASE_SET,
    "cases": [
        {"input": "danas u 18", "expected_intent": "booking", "expected_quality": "high"},
    ],
}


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
        key = tmp_db_path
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

    async def test_canary_state_defaults(self, sm, db_cfg):
        """New routes default to 'discovered' with zeroed canary counters."""

        from src.models.father import ModelRegistryRow

        async with sm() as session:
            row = ModelRegistryRow(
                model_name="test",
                route_key="r1",
                provider="openrouter",
                provider_model_id="openrouter/test",
                lifecycle_state="discovered",
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            assert row.canary_started_at is None
            assert row.canary_successful_calls == 0
            assert row.canary_error_count == 0
            assert row.canary_p99_ms is None
            assert row.canary_expires_at is None

    async def test_discovered_to_shadow(self, sm, db_cfg):
        """Promote to 'shadow' when golden_set_version exists."""

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="discovered")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "shadow"

    async def test_shadow_to_evaluated(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="shadow")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "evaluated"

    async def test_shadow_to_failed(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": [{"input": "danas u 18", "expected_intent": "booking", "expected_quality": "high"}]},
        })
        pid = await self._seed(sm, state="shadow")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "failed"

    async def test_evaluated_to_canary(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="evaluated")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "canary"

    async def test_canary_to_active(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="canary")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "active"

    async def test_canary_to_evaluated_on_failure(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": [{"input": "danas u 18", "expected_intent": "booking", "expected_quality": "high"}]},
        })
        pid = await self._seed(sm, state="canary")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "evaluated"

    async def test_active_to_deprecated(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="active")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "deprecated"

    async def test_manual_override_to_inactive(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="active")
        async with sm() as session:
            await session.execute(
                update(ModelRegistryRow)
                .where(ModelRegistryRow.id == pid)
                .values(lifecycle_state="inactive", manual_override=True)
            )
            await session.commit()
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "inactive"

    async def test_failed_route_retried_after_new_version(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="shadow")
        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": [{"input": "danas u 18", "expected_intent": "booking", "expected_quality": "high"}]},
        })
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "failed"

        # New version with valid case set
        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.1",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "evaluated"

    async def test_terminal_states_not_retried(self, sm, db_cfg):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": "booking_v1",
            "version": "1.0.0",
            "case_set": {"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
        })
        pid = await self._seed(sm, state="deprecated")
        pipeline = PromotionPipeline(db_cfg, sm)
        await pipeline.promote()
        row = await self._fetch(sm, pid)
        assert row.lifecycle_state == "deprecated"

    async def _seed(self, sm, state: str, route_key: str = "r1", **extra):
        async with sm() as session:
            row = ModelRegistryRow(
                model_name=route_key,
                route_key=route_key,
                provider="openrouter",
                provider_model_id=f"openrouter/{route_key}",
                lifecycle_state=state,
                is_active=state in ("active", "canary"),
                **extra,
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return row.id

    async def _fetch(self, sm, route_id: int) -> ModelRegistryRow:
        async with sm() as session:
            return (await session.execute(
                select(ModelRegistryRow).where(ModelRegistryRow.id == route_id)
            )).scalar_one()

    async def _seed_golden_set_version(self, db_cfg, *, case_set=None, version=GOLDEN_SET_VERSION):

        await create_golden_set_version(DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father"), {
            "name": GOLDEN_SET_NAME,
            "version": version,
            "case_set": case_set or CASE_SET,
        })


GOLDEN_SET_NAME = "booking_v1"
GOLDEN_SET_VERSION = "1.0.0"

CASE_SET = {
    "name": "booking_v1",
    "template": "frizer",
    "intent": "booking",
    "cases": [
        {"input": "zutra u 10", "expected_intent": "booking", "expected_quality": "high"},
    ],
}

CASE_SET_TAMPERED = {
    **{"name": "booking_v1", "template": "frizer", "intent": "booking", "cases": []},
    "cases": [
        {"input": "danas u 18", "expected_intent": "booking", "expected_quality": "high"},
    ],
}
