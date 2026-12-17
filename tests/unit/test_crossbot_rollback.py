import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_rollback import revoke_propagation
from src.models.child import KnowledgeBase, Owner
from src.models.father import FATHER_SCHEMA, CrossBotKBEntry, CrossBotPropagationLog


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base
    engine = create_async_engine(tmp_db_path, echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema
            t.schema = None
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
    monkeypatch.setattr("src.father.selfimprove.crossbot_rollback.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.crossbot_audit.get_sessionmaker", lambda _cfg: sm)


async def test_revoke_sets_answer_false(sm, db_cfg):
    async with sm() as session:
        owner = Owner(telegram_id=1, name="O")
        session.add(owner)
        await session.flush()
        entry = CrossBotKBEntry(template="frizer", question_hash="h", question_text="q",
                                answer_text="a", intent="price", language="sr", source_bot_id="bot-1")
        session.add(entry)
        await session.flush()
        kg = KnowledgeBase(owner_id=owner.id, question="q", answer="a", answered=True, cross_bot_source=True, template="frizer")
        session.add(kg)
        await session.flush()
        session.add(CrossBotPropagationLog(
            crossbot_kb_entry_id=entry.id, template="frizer", question_hash="h", question_text="q",
            target_bot_ids=["bot-2"], source_bot_id="bot-1", answer_text="a", status="active",
        ))
        _id = entry.id
        await session.commit()

    out = await revoke_propagation(db_cfg, _id, revoked_by="godfather", reason="wrong")
    assert out["revoked"] == 1
    async with sm() as session:
        kg = (await session.execute(select(KnowledgeBase))).scalars().first()
        assert kg.answered is False
        pl = (await session.execute(select(CrossBotPropagationLog))).scalars().first()
        assert pl.status == "revoked"
