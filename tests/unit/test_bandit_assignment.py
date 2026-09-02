import pytest
from sqlalchemy import select
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_assignment import (
    enqueue_for_review, review_approve, review_reject, build_cross_bot_digest,
)
from src.models.father import FATHER_SCHEMA, CrossBotReviewQueue


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from src.models.base import Base
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema; t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        for t, s in orig.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    from src.models.father import FATHER_SCHEMA
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.bandit_assignment.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.crossbot_audit.get_sessionmaker", lambda _cfg: sm)


async def test_enqueue_and_approve(sm, db_cfg):
    item_id = await enqueue_for_review(
        db_cfg,
        template="frizer", question_hash="h", question_text="koliko kosta bojenje",
        answer_text="Bojenje 1200 RSD", intent="price", source_bot_id="bot-1",
        confidence=0.55, target_bots=["bot-2"],
    )
    out = await review_approve(db_cfg, item_id, reviewer="godfather")
    assert out["status"] == "approved"
    async with sm() as session:
        row = (await session.execute(select(CrossBotReviewQueue).where(
            CrossBotReviewQueue.id == item_id))).scalar_one()
        assert row.status == "approved"
        assert row.reviewed_by == "godfather"


async def test_reject(sm, db_cfg):
    item_id = await enqueue_for_review(
        db_cfg,
        template="frizer", question_hash="h2", question_text="test",
        answer_text="ans", intent="price", source_bot_id="bot-1",
        confidence=0.55, target_bots=["bot-2"],
    )
    out = await review_reject(db_cfg, item_id, reviewer="owner", reason="wrong")
    assert out["status"] == "rejected"
    async with sm() as session:
        row = (await session.execute(select(CrossBotReviewQueue).where(
            CrossBotReviewQueue.id == item_id))).scalar_one()
        assert row.status == "rejected"
        assert row.reviewed_by == "owner"
