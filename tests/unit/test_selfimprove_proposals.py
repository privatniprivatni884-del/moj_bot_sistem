from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig
from src.father.selfimprove.detect import GapProposal
from src.father.selfimprove.proposals import create_or_bump_proposal
from src.models.base import Base
from src.models.father import FATHER_SCHEMA, AiDecision


@pytest.fixture
async def sm():
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def db_cfg():
    return DatabaseConfig(
        host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA
    )


@pytest.fixture(autouse=True)
def _bind_module_to_test_db(sm, monkeypatch):
    monkeypatch.setattr(
        "src.father.selfimprove.proposals.get_sessionmaker", lambda _cfg: sm
    )
    monkeypatch.setattr("src.father.selfimprove.autoapprove.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.crews.father.db.get_sessionmaker", lambda _cfg: sm)


def _make_proposal(name="bojenje") -> GapProposal:
    return GapProposal(
        gap_type="service",
        summary=f'klijent pita koliko ko\u0161ta "{name}"',
        suggestion={"name": name},
    )


async def test_creates_new_proposal(sm):
    db_cfg = DatabaseConfig(
        host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA
    )
    decision_id = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert decision_id is not None
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == decision_id))
        ).scalar_one()
        assert dec.decision_type == "content_gap"
        assert dec.status == "pending"
        assert dec.escalated_to == "godfather"


async def test_gap_key_set_on_create(sm, db_cfg):
    decision_id = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == decision_id))
        ).scalar_one()
        assert dec.gap_key == "test-123:service:bojenje"


async def test_dedup_bumps_not_creates(sm, db_cfg):
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    second = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert second is None
    async with sm() as session:
        rows = (
            await session.execute(
                select(AiDecision).where(AiDecision.decision_type == "content_gap")
            )
        ).scalars().all()
        assert len(rows) == 1
        assert rows[0].id == first
        assert json.loads(rows[0].details)["repeat_count"] == 2


async def test_ttl_expires_old_pending(sm, db_cfg):
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        dec.created_at = datetime.now() - timedelta(days=10)
        await session.commit()
    second = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert second is not None
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        assert dec.status == "expired"


async def test_daily_cap_respected(sm, db_cfg):
    for i in range(5):
        decision_id = await create_or_bump_proposal(
            db_cfg, "test-123", _make_proposal(name=f"usluga-{i}")
        )
        assert decision_id is not None
    blocked = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="kap"))
    assert blocked is None


async def test_daily_cap_is_per_bot(sm, db_cfg):
    for i in range(5):
        decision_id = await create_or_bump_proposal(
            db_cfg, "bot-a", _make_proposal(name=f"usluga-{i}")
        )
        assert decision_id is not None
    blocked = await create_or_bump_proposal(db_cfg, "bot-a", _make_proposal(name="kap"))
    assert blocked is None
    other = await create_or_bump_proposal(db_cfg, "bot-b", _make_proposal(name="drugi-bot"))
    assert other is not None


async def test_dedup_is_per_bot(sm, db_cfg):
    first = await create_or_bump_proposal(db_cfg, "bot-a", _make_proposal())
    assert first is not None
    second = await create_or_bump_proposal(db_cfg, "bot-b", _make_proposal())
    assert second is not None
    dup = await create_or_bump_proposal(db_cfg, "bot-a", _make_proposal())
    assert dup is None
    async with sm() as session:
        rows = (
            await session.execute(
                select(AiDecision).where(AiDecision.decision_type == "content_gap")
            )
        ).scalars().all()
        assert len(rows) == 2


async def test_non_pending_does_not_block_same_gap(sm, db_cfg):
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert first is not None
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        dec.status = "applied"
        await session.commit()
    second = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert second is not None
    assert second != first
    async with sm() as session:
        rows = (
            await session.execute(
                select(AiDecision).where(AiDecision.decision_type == "content_gap")
            )
        ).scalars().all()
        assert len(rows) == 2
        pending = [r for r in rows if r.status == "pending"]
        assert len(pending) == 1
        assert pending[0].gap_key == "test-123:service:bojenje"


async def test_ttl_boundary_not_expired_before_ttl(sm, db_cfg):
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="granica"))
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        dec.created_at = now_naive - timedelta(days=6.9)
        await session.commit()
    dup = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="granica"))
    assert dup is None
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        assert dec.status == "pending"


async def test_ttl_expires_after_ttl_window(sm, db_cfg):
    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="staro"))
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        dec.created_at = now_naive - timedelta(days=7.1)
        await session.commit()
    second = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="staro"))
    assert second is not None
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        assert dec.status == "expired"


async def test_daily_cap_reads_env(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_MAX_PROPOSALS_PER_BOT_DAY", "2")
    for i in range(2):
        decision_id = await create_or_bump_proposal(
            db_cfg, "test-123", _make_proposal(name=f"usluga-{i}")
        )
        assert decision_id is not None
    blocked = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="kap"))
    assert blocked is None


async def test_ttl_days_reads_env(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_PROPOSAL_TTL_DAYS", "14")
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="staro"))
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        dec.created_at = datetime.now() - timedelta(days=10)
        await session.commit()
    dup = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal(name="staro"))
    assert dup is None
    async with sm() as session:
        dec = (
            await session.execute(select(AiDecision).where(AiDecision.id == first))
        ).scalar_one()
        assert dec.status == "pending"
