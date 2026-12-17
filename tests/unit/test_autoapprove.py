# tests/unit/test_autoapprove.py

import json
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.autoapprove import (
    ELIGIBLE_GAP_TYPES,
    is_complete,
    is_eligible_gap_type,
    is_valid,
)
from src.models.child import Owner, Service
from src.models.father import FATHER_SCHEMA, AiDecision, AiDecisionLog


def test_eligible_gap_types_exclude_schedule():
    assert "service" in ELIGIBLE_GAP_TYPES
    assert "location" in ELIGIBLE_GAP_TYPES
    assert "kb_answer" in ELIGIBLE_GAP_TYPES
    assert "schedule_override" not in ELIGIBLE_GAP_TYPES


def test_is_eligible_gap_type():
    assert is_eligible_gap_type({"gap_type": "service"}) is True
    assert is_eligible_gap_type({"gap_type": "schedule_override"}) is False
    assert is_eligible_gap_type({"gap_type": "unknown"}) is False


def test_is_complete_service():
    assert is_complete({"gap_type": "service", "name": "sisanje", "price": 1500, "duration_minutes": 30}) is True
    assert is_complete({"gap_type": "service", "name": "sisanje"}) is False


def test_is_complete_location():
    assert is_complete({"gap_type": "location", "address": "Bulevar 12"}) is True
    assert is_complete({"gap_type": "location", "name": "Lokacija"}) is False


def test_is_complete_kb_answer():
    assert is_complete({"gap_type": "kb_answer", "question": "cena?", "answer": "800 RSD"}) is True
    assert is_complete({"gap_type": "kb_answer", "question": "cena?"}) is False


def test_is_valid_service_positive_numerics():
    assert is_valid({"gap_type": "service", "price": 1500, "duration_minutes": 30}) is True
    assert is_valid({"gap_type": "service", "price": 0, "duration_minutes": 30}) is False
    assert is_valid({"gap_type": "service", "price": -5, "duration_minutes": 30}) is False
    assert is_valid({"gap_type": "service", "price": 1500, "duration_minutes": 0}) is False
    assert is_valid({"gap_type": "service", "price": "abc", "duration_minutes": 30}) is False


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
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind_to_test_db(sm, monkeypatch):
    @asynccontextmanager
    async def _fake_child_session(db_cfg, bot_id):
        async with sm() as session:
            yield session

    monkeypatch.setattr("src.father.selfimprove.autoapprove.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.apply.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.apply.child_session", _fake_child_session)


async def _create_decision(sm, **fields) -> int:
    async with sm() as session:
        details = {"gap_type": fields.get("gap_type", "service"), "source_bot_id": "test-123", **fields}
        record = AiDecision(
            decision_type="content_gap",
            status="pending",
            summary="predlog",
            details=json.dumps(details),
            solution=json.dumps(details),
            escalated_to="godfather",
        )
        session.add(record)
        await session.commit()
        return record.id


async def test_master_switch_off_never_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "false")
    decision_id = await _create_decision(sm, name="bojenje", price=1800, duration_minutes=60)
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_schedule_override_never_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    decision_id = await _create_decision(
        sm, gap_type="schedule_override", day="2026-08-20", start="10:00", end="12:00"
    )
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_incomplete_proposal_not_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    decision_id = await _create_decision(sm, name="bojenje")
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_invalid_fields_not_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    # Owner must exist for apply_proposal; create one
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()
    decision_id = await _create_decision(sm, name="bojenje", price=0, duration_minutes=30)
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_all_guardrails_pass_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()
    decision_id = await _create_decision(sm, name="bojenje", price=1800, duration_minutes=60)
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is True
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "applied"
        assert dec.reviewed_by == "auto"
        assert dec.human_override is False
        assert dec.executed_at is not None
        svc = (await session.execute(select(Service))).scalars().all()
        assert len(svc) == 1
        assert svc[0].name == "bojenje"
        assert svc[0].price == 1800
        logs = (await session.execute(select(AiDecisionLog))).scalars().all()
        auto_logs = [log for log in logs if log.actor == "auto" and log.event_type == "applied"]
        assert len(auto_logs) == 1


async def test_apply_failure_leaves_pending(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    decision_id = await _create_decision(sm, name="bojenje", price=1800, duration_minutes=60)
    from src.father.selfimprove import autoapprove
    async def _boom(bot_id, decision):
        return False, "gre\u0161ka pri upisu"
    monkeypatch.setattr(autoapprove, "apply_proposal", _boom)
    result = await autoapprove.evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_missing_decision_returns_false(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", 999999, db_cfg)
    assert result is False


async def test_daily_cap_is_global_across_bots(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    monkeypatch.setenv("AUTO_APPROVE_DAILY_CAP", "2")
    from src.models.child import Owner
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()

    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    from src.models.father import AiDecision

    async def _override_bot(decision_id, bot_id, name):
        async with sm() as session:
            dec = await session.get(AiDecision, decision_id)
            dec.details = json.dumps({
                "gap_type": "service", "name": name, "price": 100,
                "duration_minutes": 30, "source_bot_id": bot_id,
            })
            await session.commit()

    # Two auto-applications across two different bots consume the shared global cap
    d1 = await _create_decision(sm, name="a1", price=100, duration_minutes=30)
    await _override_bot(d1, "bot-a", "a1")
    assert await evaluate_and_autoapply("bot-a", d1, db_cfg) is True

    d2 = await _create_decision(sm, name="b1", price=100, duration_minutes=30)
    await _override_bot(d2, "bot-b", "b1")
    assert await evaluate_and_autoapply("bot-b", d2, db_cfg) is True

    # Third application (third bot) must be blocked by the global cap of 2
    d3 = await _create_decision(sm, name="c1", price=100, duration_minutes=30)
    await _override_bot(d3, "bot-c", "c1")
    assert await evaluate_and_autoapply("bot-c", d3, db_cfg) is False


async def test_cooldown_blocks_after_worsened(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    from src.models.child import Owner
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()

    from datetime import datetime, timezone

    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    from src.models.father import AiDecision

    # A prior auto-applied decision measured 'worsened' recently
    async with sm() as session:
        session.add(AiDecision(
            decision_type="content_gap",
            status="applied",
            reviewed_by="auto",
            human_override=False,
            outcome_status="worsened",
            last_measured_at=datetime.now(timezone.utc).replace(tzinfo=None),
            details=json.dumps({"gap_type": "service", "name": "old", "source_bot_id": "bot-a"}),
            solution="{}",
            gap_key="bot-a:service:old",
        ))
        await session.commit()

    decision_id = await _create_decision(sm, name="novi", price=1800, duration_minutes=60)
    assert await evaluate_and_autoapply("test-123", decision_id, db_cfg) is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_kb_answer_auto_approve(sm, db_cfg, monkeypatch):
    """kb_answer gap type should auto-approve when complete and valid."""
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    from src.models.child import Owner
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()

    from src.father.selfimprove.autoapprove import evaluate_and_autoapply

    decision_id = await _create_decision(
        sm,
        gap_type="kb_answer",
        question="koliko kosta depilacija?",
        answer="depilacija kosta 800 RSD",
    )
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is True
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "applied"
        assert dec.reviewed_by == "auto"
        assert dec.human_override is False
        assert dec.executed_at is not None
        from src.models.child import KnowledgeBase
        kb = (await session.execute(select(KnowledgeBase))).scalars().all()
        assert len(kb) == 1
        assert kb[0].question == "koliko kosta depilacija?"
        assert kb[0].answer == "depilacija kosta 800 RSD"
