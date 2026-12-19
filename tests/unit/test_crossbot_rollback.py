import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_rollback import revoke_propagation
from src.models.child import KnowledgeBase, Owner
from src.models.father import CrossBotKBEntry, CrossBotPropagationLog


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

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
