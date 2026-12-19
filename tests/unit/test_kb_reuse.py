import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.answer_generators import AnswerResult
from src.father.selfimprove.proactive_kb import (
    _normalize_question_tokenized,
    find_similar_kb,
    merge_fields,
)
from src.models.child import KnowledgeBase, Owner


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

def test_normalize_tokenized():
    result = _normalize_question_tokenized("koliko kosta sisanje?")
    assert "kosta" in result
    assert "sisanje" in result

async def test_find_similar_matches_existing_kb(sm):
    async with sm() as session:
        owner = Owner(telegram_id=1, name="Vlasnik")
        session.add(owner)
        await session.commit()
        owner_id = owner.id
        session.add(KnowledgeBase(
            owner_id=owner_id, question="koliko kosta sisanje?",
            answer="Usluga sisanje kosta 500 RSD, trajanje 30 min",
            answered=True, proactive_source=True,
        ))
        await session.commit()

    async with sm() as session:
        result = await find_similar_kb("bot-1", "koliko kosta sisanje?", "price", session)
    assert result is not None
    assert result.question == "koliko kosta sisanje?"

async def test_merge_fields_completes_partial(sm):
    async with sm() as session:
        kb = KnowledgeBase(
            owner_id=999, question="koliko kosta sisanje?",
            answer="Usluga sisanje kosta 500 RSD", answered=True,
            proactive_source=True,
        )
        res = AnswerResult(
            answer="Usluga sisanje kosta 500 RSD, trajanje 30 min",
            confidence=0.95, source="context",
            metadata={"partial_fields": []},
        )
        merged = await merge_fields(session, kb, res)
        assert merged is True
        assert "trajanje 30 min" in kb.answer
