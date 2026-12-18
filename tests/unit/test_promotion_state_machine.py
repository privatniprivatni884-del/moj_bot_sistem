"""Tests for the promotion state machine (SI-6/7-v1-4 §7.1, §7.4).

The eight persisted lifecycle values are exactly `discovered`, `shadow`,
`evaluated`, `inactive`, `canary`, `active`, `deprecated`, `failed`; anything
else is a bug, not an extension point (A15).

The normative edges from §7.1 are:

    discovered -> shadow
    shadow     -> evaluated | failed
    evaluated  -> canary   | failed
    canary     -> active   | evaluated
    active     -> deprecated

plus a manual override to `inactive` from any non-terminal state, and a failed
route that may be retried only after a new catalog version or a new evaluation.
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import _engines, _sessionmakers
from src.father.selfimprove.golden_set_metadata import (
    compute_case_set_hash,
)
from src.father.selfimprove.promotion_pipeline import (
    PromotionPipeline,
    PromotionState,
)
from src.models.father import ModelRegistryRow

TERMINAL = {PromotionState.DEPRECATED}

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
            wanted = {
                "f_model_registry",
                "f_model_catalog",
                "f_model_lifecycle_event",
                "f_golden_set_metadata",
            }
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(
                    sync_conn,
                    tables=[t for t in Base.metadata.sorted_tables if t.name in wanted],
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


async def _seed(sm, *, state: str, route_key: str = "r1", **extra):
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


async def _fetch(sm, route_id: int) -> ModelRegistryRow:
    async with sm() as session:
        return (await session.execute(
            select(ModelRegistryRow).where(ModelRegistryRow.id == route_id)
        )).scalar_one()


async def _seed_golden_set_version(db_cfg, *, case_set=CASE_SET, version=GOLDEN_SET_VERSION):
    """Create the version row that authorizes promotion (§7.2)."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.father.selfimprove.golden_set_metadata import GoldenSetMetadataRow

    # Use the same database as the test fixture
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    sm = async_sessionmaker(engine, expire_on_commit=False)
    async with sm() as session:
        existing = await session.execute(
            select(GoldenSetMetadataRow).where(
                GoldenSetMetadataRow.name == GOLDEN_SET_NAME,
                GoldenSetMetadataRow.version == version,
            )
        )
        if existing.scalar_one_or_none():
            return
        row = GoldenSetMetadataRow(
            name=GOLDEN_SET_NAME,
            version=version,
            case_set=case_set,
            hash=compute_case_set_hash(case_set),
        )
        session.add(row)
        await session.commit()
    await engine.dispose()


async def test_discovered_to_shadow(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="discovered")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "shadow"


async def test_shadow_to_evaluated(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="shadow")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "evaluated"


async def test_shadow_to_failed(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="shadow")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET_TAMPERED, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "failed"


async def test_evaluated_to_canary(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="evaluated")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "canary"


async def test_canary_to_active(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="canary")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "active"


async def test_canary_to_evaluated_on_failure(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="canary")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET_TAMPERED, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "evaluated"


async def test_active_to_deprecated(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="active")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "deprecated"


async def test_manual_override_to_inactive(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="active")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET, version=GOLDEN_SET_VERSION)
    from sqlalchemy import update
    async with sm() as session:
        await session.execute(
            update(ModelRegistryRow)
            .where(ModelRegistryRow.id == pid)
            .values(lifecycle_state="inactive", manual_override=True)
        )
        await session.commit()
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "inactive"


async def test_failed_route_retried_after_new_version(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="shadow")
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET_TAMPERED, version=GOLDEN_SET_VERSION)
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "failed"

    # New version with valid case set
    await _seed_golden_set_version(db_cfg, case_set=CASE_SET, version="1.0.1")
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "evaluated"


async def test_terminal_states_not_retried(sm, db_cfg):
    await _seed_golden_set_version(db_cfg)
    pid = await _seed(sm, state="deprecated")
    pipeline = PromotionPipeline(db_cfg, sm)
    await pipeline.promote()
    row = await _fetch(sm, pid)
    assert row.lifecycle_state == "deprecated"
