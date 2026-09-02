import pytest
from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_quality import evaluate_propagation_candidate, evaluate_pending_candidates
from src.models.father import FATHER_SCHEMA, CrossBotKBEntry, BotRegistry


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
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.crossbot_quality.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setenv("CROSS_BOT_QUALITY_GATES", "true")
    monkeypatch.setenv("CROSS_BOT_AUTO_THRESHOLD", "0.7")
    monkeypatch.setenv("CROSS_BOT_REVIEW_THRESHOLD", "0.4")


def _entry(conf=0.8, vol=800, unique=9):
    e = CrossBotKBEntry(
        template="frizer", question_hash="h", question_text="q", answer_text="a",
        intent="price", language="sr", source_bot_id="bot-1",
        confidence=conf, source_bot_appointments=vol, unique_bots=unique,
    )
    return e


async def _async_return(val):
    return val


async def test_high_confidence_auto_propagate():
    import src.father.selfimprove.crossbot_quality as cq
    cq._get_template_bot_count = lambda t, db: _async_return(10)
    res = await cq.evaluate_propagation_candidate(_entry())
    assert res["status"] == "auto_propagate"
    assert res["confidence"] >= 0.7
    assert "source_conf" in res["breakdown"]


async def test_low_confidence_fails():
    import src.father.selfimprove.crossbot_quality as cq
    cq._get_template_bot_count = lambda t, db: _async_return(10)
    res = await cq.evaluate_propagation_candidate(_entry(conf=0.2, vol=0, unique=1))
    assert res["status"] == "failed"


async def test_review_threshold():
    import src.father.selfimprove.crossbot_quality as cq
    cq._get_template_bot_count = lambda t, db: _async_return(10)
    res = await cq.evaluate_propagation_candidate(_entry(conf=0.5, vol=500, unique=5))
    assert res["status"] == "review"
