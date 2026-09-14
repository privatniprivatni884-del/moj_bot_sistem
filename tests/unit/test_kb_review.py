import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.kb_review import build_digest, review_approve, review_reject
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, ProactiveKBQueue


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base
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
