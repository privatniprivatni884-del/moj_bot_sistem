from __future__ import annotations

import json
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import select

from src.father.selfimprove.apply import apply_proposal
from src.models.child import KnowledgeBase, Owner, Service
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
        logs = (await session.execute(select(AiDecisionLog))).scalars().all()
        assert len(logs) == 1
        assert logs[0].event_type == "applied"
        assert logs[0].actor == "agent"
        assert logs[0].new_status == "applied"
        assert logs[0].previous_status == "pending"
