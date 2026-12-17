from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.kb_review import (
    assign_reviewer,
    build_digest,
    complete_review,
    get_sla_status,
    mark_review_started,
    review_approve,
    review_reject,
)
from src.models.child import Owner
from src.models.father import (
    FATHER_SCHEMA,
    BotRegistry,
    KBReviewAudit,
    KBReviewConfig,
    ProactiveKBQueue,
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
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.kb_review.get_sessionmaker", lambda _cfg: sm)


async def _seed(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="koliko kosta bojenje?",
            normalized_question="sr:price:koliko kosta bojenje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.5,
            generated_answer="Bojenje 1000 RSD",
        ))
        await session.commit()


async def test_review_approve(sm, db_cfg):
    await _seed(sm)
    status = await review_approve(db_cfg, 1, edited_answer="Bojenje 1200 RSD")
    assert status == "approved"


async def test_review_reject(sm, db_cfg):
    await _seed(sm)
    status = await review_reject(db_cfg, 1)
    assert status == "rejected"


async def test_build_digest_lists_review_items(sm, db_cfg):
    await _seed(sm)
    digest = await build_digest(db_cfg)
    assert digest["stats"]["review_pending"] == 1
    assert len(digest["review_queue"]) == 1


def test_sla_badge():
    from datetime import datetime, timedelta, timezone

    from src.father.selfimprove.kb_review import get_sla_status
    due_soon = datetime.now(timezone.utc) + timedelta(hours=2)
    assert get_sla_status(due_soon) == "yellow"
    overdue = datetime.now(timezone.utc) - timedelta(hours=1)
    assert get_sla_status(overdue) == "red"


def test_sla_badge_thresholds():
    now = datetime.now(timezone.utc)
    assert get_sla_status(now + timedelta(hours=12), sla_hours=24) == "green"
    assert get_sla_status(now + timedelta(hours=4), sla_hours=24) == "yellow"
    assert get_sla_status(now - timedelta(hours=2), sla_hours=24) == "red"
    assert get_sla_status(now - timedelta(hours=26), sla_hours=24) == "expired"
    assert get_sla_status(None) == "green"


async def _seed_reviewers(sm):
    async with sm() as session:
        o1 = Owner(telegram_id=1001, name="Pregledac 1")
        o2 = Owner(telegram_id=1002, name="Pregledac 2")
        session.add_all([o1, o2])
        await session.flush()
        session.add(BotRegistry(
            bot_id="bot-1", token_encrypted="t", owner_telegram_id=1001
        ))
        session.add(KBReviewConfig(bot_id="bot-1", reviewer_ids=[o1.id, o2.id]))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="zauzeto pitanje?",
            normalized_question="sr:price:zauzeto pitanje",
            intent="price", language="sr", occurrence_count=1,
            status="review", confidence=0.5,
            generated_answer="Odgovor", review_assignee_id=o2.id,
        ))
        await session.commit()


async def test_assign_reviewer_least_loaded(sm):
    await _seed_reviewers(sm)
    async with sm() as session:
        owner = await assign_reviewer("bot-1", session)
        assert owner is not None
        assert owner.telegram_id == 1001


async def test_assign_reviewer_default_owner(sm):
    async with sm() as session:
        o1 = Owner(telegram_id=3001, name="Vlasnik")
        session.add(o1)
        await session.flush()
        session.add(BotRegistry(
            bot_id="bot-x", token_encrypted="t", owner_telegram_id=3001
        ))
        await session.commit()
        owner = await assign_reviewer("bot-x", session)
        assert owner is not None
        assert owner.telegram_id == 3001


async def test_assign_reviewer_no_owner(sm):
    async with sm() as session:
        assert await assign_reviewer("bot-missing", session) is None


async def test_review_helpers_set_timestamps(sm):
    async with sm() as session:
        item = ProactiveKBQueue(
            bot_id="bot-1", question_text="za pregled?",
            normalized_question="sr:price:za pregled",
            intent="price", language="sr", occurrence_count=1,
            status="review", confidence=0.5,
            generated_answer="Odgovor",
        )
        reviewer = Owner(telegram_id=2001, name="Recenzent")
        session.add_all([item, reviewer])
        await session.flush()
        mark_review_started(item, reviewer)
        assert item.review_assignee_id == reviewer.id
        assert item.review_started_at is not None
        complete_review(item, "APPROVED", session=session,
                        old_answer="Odgovor", new_answer="Odgovor",
                        reviewer_id=reviewer.id)
        assert item.review_decision == "APPROVED"
        assert item.review_completed_at is not None
        await session.flush()
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == item.id
        assert record.reviewer_id == reviewer.id
        assert record.action == "APPROVED"
        assert record.old_values == {"answer": "Odgovor"}
        assert record.new_values == {"answer": "Odgovor"}


def test_compute_review_diff():
    from src.father.selfimprove.kb_review import compute_review_diff

    assert compute_review_diff("old", "new", "EDITED") == {
        "old": "old", "new": "new", "action": "EDITED",
    }


async def test_audit_trail_logs_diff(sm):
    from src.father.selfimprove.kb_review import log_review_action

    async with sm() as session:
        item = ProactiveKBQueue(
            bot_id="bot-1", question_text="audit q?",
            normalized_question="sr:price:audit q?",
            intent="price", language="sr", occurrence_count=1,
            status="review", confidence=0.5,
            generated_answer="Stari odgovor",
        )
        reviewer = Owner(telegram_id=2002, name="Recenzent")
        session.add_all([item, reviewer])
        await session.flush()
        log_review_action(
            item.id, reviewer.id, "APPROVED",
            old_answer="Stari odgovor", new_answer="Novi odgovor",
            session=session,
        )
        await session.commit()
        record = (await session.execute(select(KBReviewAudit))).scalar_one()
        assert record.queue_entry_id == item.id
        assert record.reviewer_id == reviewer.id
        assert record.action == "APPROVED"
        assert record.old_values == {"answer": "Stari odgovor"}
        assert record.new_values == {"answer": "Novi odgovor"}
