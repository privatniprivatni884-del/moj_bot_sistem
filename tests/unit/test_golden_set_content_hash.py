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


class TestModelColumn:
    def test_metadata_row_has_content_hash_column(self):
        assert hasattr(GoldenSetMetadata, "content_sha256")


class TestComputeCaseSetHash:
    def test_returns_64_char_hex(self):
        digest = compute_case_set_hash(CASE_SET_A)
        assert len(digest) == 64
        assert set(digest) <= set("0123456789abcdef")

    def test_is_deterministic(self):
        assert compute_case_set_hash(CASE_SET_A) == compute_case_set_hash(CASE_SET_A)

    def test_ignores_object_key_order(self):
        """Object key ordering in the JSON must not change the digest."""
        assert compute_case_set_hash(CASE_SET_A) == compute_case_set_hash(CASE_SET_A_REORDERED)

    def test_case_order_is_significant(self):
        """The hash proves which cases were sent, so array order is part of it."""
        assert compute_case_set_hash(CASE_SET_A) != compute_case_set_hash(
            CASE_SET_REORDERED_CASES
        )

    def test_changes_when_cases_change(self):
        assert compute_case_set_hash(CASE_SET_A) != compute_case_set_hash(CASE_SET_TAMPERED)

    def test_matches_manual_sha256_of_canonical_json(self):
        """Pins the canonical serialization: sorted keys, compact separators, UTF-8."""
        import hashlib
        import json

        canonical = json.dumps(
            CASE_SET_A, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        assert compute_case_set_hash(CASE_SET_A) == hashlib.sha256(
            canonical.encode("utf-8")
        ).hexdigest()


class TestWriter:
    async def test_stores_hash_on_version_row(self, sm, db_cfg):
        await create_golden_set_version(
            db_cfg, "booking_v1", "1.0.0", "desc", {"tag": "v"}, "author",
            case_set=CASE_SET_A,
        )

        async with sm() as session:
            row = (
                await session.execute(
                    GoldenSetMetadata.__table__.select().where(
                        GoldenSetMetadata.__table__.c.name == "booking_v1"
                    )
                )
            ).first()

        assert row is not None
        assert row.content_sha256 == compute_case_set_hash(CASE_SET_A)

    async def test_hash_is_null_when_no_case_set_supplied(self, sm, db_cfg):
        """Backward compatible: existing positional callers stay valid."""
        obj = await create_golden_set_version(db_cfg, "legacy_set", "1.0.0")

        assert obj.content_sha256 is None

    async def test_positional_call_signature_preserved(self, sm, db_cfg):
        obj = await create_golden_set_version(
            db_cfg, "positional", "1.0.0", "desc", {"tag": "val"}, "author"
        )
        assert obj.author == "author"
        assert obj.description == "desc"


class TestVerify:
    async def test_matching_hash_verifies(self, sm, db_cfg):
        await create_golden_set_version(
            db_cfg, "booking_v1", "1.0.0", case_set=CASE_SET_A
        )

        assert await verify_case_set_hash(db_cfg, "booking_v1", "1.0.0", CASE_SET_A) is True

    async def test_tampered_case_set_fails_verification(self, sm, db_cfg):
        await create_golden_set_version(
            db_cfg, "booking_v1", "1.0.0", case_set=CASE_SET_A
        )

        assert await verify_case_set_hash(
            db_cfg, "booking_v1", "1.0.0", CASE_SET_TAMPERED
        ) is False

    async def test_missing_stored_hash_blocks_promotion(self, sm, db_cfg):
        """A21: a version row without a stored hash cannot authorize promotion."""
        await create_golden_set_version(db_cfg, "booking_v1", "1.0.0")

        assert await verify_case_set_hash(
            db_cfg, "booking_v1", "1.0.0", CASE_SET_A
        ) is False

    async def test_unknown_version_blocks_promotion(self, sm, db_cfg):
        assert await verify_case_set_hash(
            db_cfg, "absent", "9.9.9", CASE_SET_A
        ) is False
