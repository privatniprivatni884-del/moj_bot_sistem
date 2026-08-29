from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import date, time

import pytest
from sqlalchemy import select

from src.father.selfimprove.apply import apply_proposal
from src.models.child import KnowledgeBase, Owner, ScheduleOverride, Service
from src.models.father import AiDecision, AiDecisionLog


@pytest.fixture
async def child_sm(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()
    return sm


@pytest.fixture(autouse=True)
def _bind_to_test_db(sm, monkeypatch):
    @asynccontextmanager
    async def _fake_child_session(db_cfg, bot_id):
        async with sm() as session:
            yield session

    monkeypatch.setattr("src.father.selfimprove.apply.child_session", _fake_child_session)
    monkeypatch.setattr("src.father.selfimprove.apply.get_sessionmaker", lambda _cfg: sm)


def _decision(gap_type: str, **fields) -> dict:
    return {"details": json.dumps({"gap_type": gap_type, **fields})}


async def test_apply_service_inserts_new(child_sm):
    decision = _decision("service", name="bojenje", price=1800, duration_minutes=60)
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is True
    async with child_sm() as session:
        rows = (await session.execute(select(Service))).scalars().all()
        assert len(rows) == 1
        assert rows[0].name == "bojenje"
        assert rows[0].price == 1800
        assert rows[0].duration_minutes == 60


async def test_apply_service_conflict(child_sm):
    async with child_sm() as session:
        session.add(Service(owner_id=1, name="bojenje", price=1000, duration_minutes=30))
        await session.commit()
    decision = _decision("service", name="bojenje", price=1800, duration_minutes=60)
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "ve\u0107 postoji" in msg


async def test_apply_kb_answer_inserts(child_sm):
    decision = _decision(
        "kb_answer", question="koliko kosta depilacija?", answer="depilacija kosta 800 RSD"
    )
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is True
    async with child_sm() as session:
        rows = (await session.execute(select(KnowledgeBase))).scalars().all()
        assert len(rows) == 1
        assert rows[0].question == "koliko kosta depilacija?"
        assert rows[0].answer == "depilacija kosta 800 RSD"


async def test_apply_records_applied_log_and_status(child_sm):
    async with child_sm() as session:
        dec = AiDecision(decision_type="content_gap", status="pending", summary="predlog")
        session.add(dec)
        await session.commit()
        decision_id = dec.id
    decision = _decision("service", name="farbanje", price=2500, duration_minutes=90)
    decision["id"] = decision_id
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is True
    async with child_sm() as session:
        row = (
            await session.execute(select(AiDecision).where(AiDecision.id == decision_id))
        ).scalar_one()
        assert row.status == "applied"
        assert row.executed_at is not None
        # SQLite doesn't preserve tzinfo; in production (PostgreSQL) it would be timezone-aware
        # assert row.executed_at.tzinfo is not None
        logs = (await session.execute(select(AiDecisionLog))).scalars().all()
        assert len(logs) == 1
        assert logs[0].event_type == "applied"
        assert logs[0].actor == "agent"
        assert logs[0].new_status == "applied"
        assert logs[0].previous_status == "pending"


async def test_apply_schedule_override_inserts(child_sm):
    decision = _decision(
        "schedule_override", day="2026-08-20", start="10:00", end="12:00"
    )
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is True
    async with child_sm() as session:
        rows = (await session.execute(select(ScheduleOverride))).scalars().all()
        assert len(rows) == 1
        assert rows[0].override_date == date(2026, 8, 20)
        assert rows[0].start_time == time(10, 0)
        assert rows[0].end_time == time(12, 0)
        assert rows[0].is_closed is False


async def test_apply_schedule_override_with_seconds(child_sm):
    decision = _decision(
        "schedule_override", day="2026-08-20", start="10:00:00", end="12:00:00"
    )
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is True
    async with child_sm() as session:
        rows = (await session.execute(select(ScheduleOverride))).scalars().all()
        assert len(rows) == 1
        assert rows[0].override_date == date(2026, 8, 20)
        assert rows[0].start_time == time(10, 0)
        assert rows[0].end_time == time(12, 0)


async def test_apply_schedule_override_malformed_day(child_sm):
    decision = _decision(
        "schedule_override", day="2026-13-45", start="10:00", end="12:00"
    )
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "neispravan format" in msg


async def test_apply_unknown_gap_type(child_sm):
    decision = _decision("unknown_type")
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False


async def test_apply_service_price_float_string(child_sm):
    decision = _decision("service", name="bojenje", price="1800.0", duration_minutes="60")
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is True
    async with child_sm() as session:
        rows = (await session.execute(select(Service))).scalars().all()
        assert len(rows) == 1
        assert rows[0].price == 1800
        assert rows[0].duration_minutes == 60


async def test_apply_service_invalid_price(child_sm):
    decision = _decision("service", name="bojenje", price="abc", duration_minutes=30)
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "neispravna cena" in msg


async def test_apply_service_missing_price_rejected(child_sm):
    decision = _decision("service", name="bojenje", duration_minutes=60)
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "nedostaje cena" in msg


async def test_apply_service_missing_duration_rejected(child_sm):
    decision = _decision("service", name="bojenje", price=1800)
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "nedostaje trajanje" in msg


async def test_apply_service_missing_name_rejected(child_sm):
    decision = _decision("service", price=1800, duration_minutes=60)
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "nedostaje naziv" in msg


async def test_apply_location_missing_address_rejected(child_sm):
    decision = _decision("location", name="Lokacija")
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "nedostaje adresa" in msg


async def test_apply_schedule_missing_day_rejected(child_sm):
    decision = _decision("schedule_override", start="10:00", end="12:00")
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "nedostaje termin" in msg


async def test_record_applied_sets_executed_at(child_sm):
    """_record_applied should set executed_at on the decision."""
    from src.config import DatabaseConfig
    from src.father.selfimprove.apply import _record_applied
    from src.models.father import AiDecision

    async with child_sm() as session:
        dec = AiDecision(decision_type="content_gap", status="pending", summary="test")
        session.add(dec)
        await session.commit()
        decision_id = dec.id

    decision = {"id": decision_id, "details": json.dumps({"gap_type": "service", "name": "test", "price": 100, "duration_minutes": 30})}

    db_cfg = DatabaseConfig(
        host="localhost",
        port=5432,
        user="test",
        password="test",
        database="test",
        db_schema="father"
    )

    await _record_applied(db_cfg, decision)

    async with child_sm() as session:
        row = await session.get(AiDecision, decision_id)
        assert row.status == "applied"
        assert row.executed_at is not None
        # SQLite doesn't preserve tzinfo; in production (PostgreSQL) this would be timezone-aware
        # assert row.executed_at.tzinfo is not None  # timezone-aware
