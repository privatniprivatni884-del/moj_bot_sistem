from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig
from src.father.selfimprove.feedback import store_feedback
from src.father.selfimprove.outcome_tracker import backfill_all, measure_outcome
from src.models.base import Base
from src.models.father import FATHER_SCHEMA, AiDecision, OutcomeMeasurement, QuestionLog


@pytest.fixture
async def sm(tmp_db_path):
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
    return DatabaseConfig(
        host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA
    )


@pytest.fixture(autouse=True)
def _bind_get_sessionmaker(sm, monkeypatch):
    monkeypatch.setattr(
        "src.father.selfimprove.outcome_tracker.get_sessionmaker", lambda _cfg: sm
    )
    monkeypatch.setattr(
        "src.father.selfimprove.feedback.get_sessionmaker", lambda _cfg: sm
    )


async def _seed_decision(
    sm,
    *,
    status: str = "applied",
    executed_at: datetime | None,
    gap_type: str = "service",
    source_bot_id: str = "bot-a",
) -> int:
    decision = AiDecision(
        decision_type="content_gap",
        status=status,
        summary="reduce repeat questions",
        details=json.dumps(
            {"gap_type": gap_type, "source_bot_id": source_bot_id}
        ),
        solution="{}",
        gap_key=f"{source_bot_id}:{gap_type}:name",
        executed_at=executed_at,
    )
    async with sm() as session:
        session.add(decision)
        await session.commit()
        return decision.id


async def _seed_questions(
    sm,
    bot_id: str,
    intent: str,
    created_at: datetime,
    count: int,
) -> None:
    async with sm() as session:
        for _ in range(count):
            session.add(
                QuestionLog(
                    bot_id=bot_id,
                    question_text="how much?",
                    detected_intent=intent,
                    created_at=created_at,
                )
            )
        await session.commit()


async def _get_measurements(sm) -> list[OutcomeMeasurement]:
    async with sm() as session:
        result = await session.execute(
            select(OutcomeMeasurement).order_by(OutcomeMeasurement.id)
        )
        return list(result.scalars().all())


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def test_measure_outcome_computes_reduction(sm, db_cfg):
    executed_at = _now() - timedelta(days=8)
    decision_id = await _seed_decision(
        sm, executed_at=executed_at, gap_type="service", source_bot_id="bot-a"
    )
    await _seed_questions(sm, "bot-a", "price", executed_at - timedelta(days=1), 8)
    await _seed_questions(sm, "bot-a", "price", executed_at + timedelta(days=1), 2)

    measurements = await _get_measurements(sm)
    assert measurements == []

    m = await measure_outcome(decision_id, window_days=7, db_cfg=db_cfg)

    assert m is not None
    assert m.metric_type == "question_reduction"
    assert m.sample_before == 8
    assert m.sample_after == 2
    assert m.outcome_status == "improved"
    assert m.metric_value == pytest.approx((8 - 2) / 8)

    async with sm() as session:
        dec = (await session.get(AiDecision, decision_id))
        assert dec.outcome_status == "improved"
        assert dec.last_measured_at is not None
        assert dec.first_measured_at is not None


async def test_measure_outcome_insufficient_sample(sm, db_cfg):
    executed_at = _now() - timedelta(days=8)
    decision_id = await _seed_decision(sm, executed_at=executed_at)
    await _seed_questions(sm, "bot-a", "price", executed_at + timedelta(days=1), 2)

    m = await measure_outcome(decision_id, window_days=7, db_cfg=db_cfg)

    assert m is not None
    assert m.sample_before == 0
    assert m.outcome_status == "insufficient_data"
    assert m.metric_value == 0.0


async def test_measure_outcome_returns_none_when_no_executed_at(sm, db_cfg):
    decision_id = await _seed_decision(sm, executed_at=None)

    m = await measure_outcome(decision_id, window_days=7, db_cfg=db_cfg)

    assert m is None


async def test_measure_outcome_returns_none_when_not_due(sm, db_cfg):
    executed_at = _now() - timedelta(days=1)
    decision_id = await _seed_decision(sm, executed_at=executed_at)

    m = await measure_outcome(decision_id, window_days=7, db_cfg=db_cfg)

    assert m is None


async def test_store_feedback_creates_measurement(sm, db_cfg):
    m = await store_feedback(
        bot_id="bot-a", feedback_type="booking", score=4, decision_id=7, db_cfg=db_cfg
    )

    assert m is not None
    assert m.metric_type == "feedback_score"
    assert m.metric_value == pytest.approx(4.0)
    assert m.outcome_status == "feedback"
    assert m.decision_id == 7
    assert m.measurement_window_days == 0

    stored = await _get_measurements(sm)
    assert len(stored) == 1
    assert stored[0].metric_type == "feedback_score"
    assert stored[0].details == json.dumps({"feedback_type": "booking"})


async def test_store_feedback_defaults_decision_id_to_zero(sm, db_cfg):
    m = await store_feedback(bot_id="bot-a", feedback_type="visit", score=5, db_cfg=db_cfg)

    assert m is not None
    assert m.decision_id == 0


async def test_store_feedback_rejects_invalid_type(sm, db_cfg):
    m = await store_feedback(
        bot_id="bot-a", feedback_type="bogus", score=4, db_cfg=db_cfg
    )
    assert m is None
    assert await _get_measurements(sm) == []


async def test_store_feedback_rejects_invalid_score(sm, db_cfg):
    m = await store_feedback(
        bot_id="bot-a", feedback_type="booking", score=9, db_cfg=db_cfg
    )
    assert m is None
    assert await _get_measurements(sm) == []


async def test_backfill_measures_due_decisions_only(sm, db_cfg):
    due_id = await _seed_decision(
        sm, executed_at=_now() - timedelta(days=8), source_bot_id="bot-a"
    )
    not_due_id = await _seed_decision(
        sm, executed_at=_now() - timedelta(days=1), source_bot_id="bot-b"
    )
    await _seed_questions(sm, "bot-a", "price", _now() - timedelta(days=2), 5)
    await _seed_questions(sm, "bot-a", "price", _now() - timedelta(days=1), 1)

    results = await backfill_all(windows=[7], db_cfg=db_cfg)

    assert len(results) == 1
    measured_ids = {m.decision_id for m in results}
    assert due_id in measured_ids
    assert not_due_id not in measured_ids
