"""Tests for golden-set content hashing (SI-6/7-v1-4 §7.2, A21).

Promotion is blocked unless the SHA-256 recomputed over the exact case set that
was loaded matches the hash stored on the golden-set version row.
"""
from __future__ import annotations

import pytest

from src.config import DatabaseConfig
from src.database import _engines, _sessionmakers
from src.father.selfimprove.golden_set_metadata import (
    compute_case_set_hash,
    create_golden_set_version,
    verify_case_set_hash,
)
from src.models.father import GoldenSetMetadata

CASE_SET_A = {
    "name": "booking_v1",
    "template": "frizer",
    "intent": "booking",
    "cases": [
        {"input": "zutra u 10", "expected_intent": "booking", "expected_quality": "high"},
        {"input": "u 15", "expected_intent": "booking", "expected_quality": "medium"},
    ],
}

CASE_SET_A_REORDERED = {
    "intent": "booking",
    "template": "frizer",
    "name": "booking_v1",
    "cases": CASE_SET_A["cases"],
}

CASE_SET_REORDERED_CASES = {
    **CASE_SET_A,
    "cases": list(reversed(CASE_SET_A["cases"])),
}

CASE_SET_TAMPERED = {
    **CASE_SET_A,
    "cases": [
        {"input": "zutra u 10", "expected_intent": "booking", "expected_quality": "high"}
    ],
}


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import src.models.father  # noqa: F401  (populates Base.metadata)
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
                        if t.name == "f_golden_set_metadata"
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


async def test_hash_deterministic(db_cfg):
    h1 = compute_case_set_hash(CASE_SET_A)
    h2 = compute_case_set_hash(CASE_SET_A_REORDERED)
    assert h1 == h2


async def test_hash_reordered_cases(db_cfg):
    h1 = compute_case_set_hash(CASE_SET_A)
    h2 = compute_case_set_hash(CASE_SET_REORDERED_CASES)
    assert h1 == h2


async def test_hash_tampered_changes(db_cfg):
    h1 = compute_case_set_hash(CASE_SET_A)
    h2 = compute_case_set_hash(CASE_SET_TAMPERED)
    assert h1 != h2


async def test_create_golden_set_version(db_cfg):
    v = await create_golden_set_version(db_cfg, "booking_v1", "1.0.0", CASE_SET_A)
    assert v is not None
    assert v.name == "booking_v1"
    assert v.version == "1.0.0"


async def test_verify_case_set_hash_match(db_cfg):
    v = await create_golden_set_version(db_cfg, "booking_v1", "1.0.0", CASE_SET_A)
    assert verify_case_set_hash(db_cfg, "booking_v1", "1.0.0", CASE_SET_A)


async def test_verify_case_set_hash_mismatch(db_cfg):
    v = await create_golden_set_version(db_cfg, "booking_v1", "1.0.0", CASE_SET_A)
    assert not verify_case_set_hash(db_cfg, "booking_v1", "1.0.0", CASE_SET_TAMPERED)


async def test_verify_reordered_cases(db_cfg):
    v = await create_golden_set_version(db_cfg, "booking_v1", "1.0.0", CASE_SET_A)
    assert verify_case_set_hash(db_cfg, "booking_v1", "1.0.0", CASE_SET_REORDERED_CASES)


async def test_verify_reordered_fields(db_cfg):
    v = await create_golden_set_version(db_cfg, "booking_v1", "1.0.0", CASE_SET_A)
    assert verify_case_set_hash(db_cfg, "booking_v1", "1.0.0", CASE_SET_A_REORDERED)