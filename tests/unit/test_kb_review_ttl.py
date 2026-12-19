from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.proactive_kb import expire_old_reviews
from src.models.father import ProactiveKBQueue


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.review_ops.get_sessionmaker", lambda _cfg: sm)

async def _seed(sm):
    async with sm() as session:
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="staro pitanje?",
            normalized_question="sr:price:staro pitanje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.5,
            generated_answer="Odgovor",
            created_at=datetime.now() - timedelta(days=10),
        ))
        session.add(ProactiveKBQueue(
            bot_id="bot-1", question_text="sveze pitanje?",
            normalized_question="sr:price:sveze pitanje",
            intent="price", language="sr", occurrence_count=3,
            status="review", confidence=0.6,
            generated_answer="Odgovor2",
            created_at=datetime.now(),
        ))
        await session.commit()

async def test_expire_old_reviews(sm, db_cfg):
    await _seed(sm)
    expired = await expire_old_reviews(db_cfg, ttl_days=7)
    assert expired == 1
    async with sm() as session:
        items = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        by_q = {i.question_text: i for i in items}
        assert by_q["staro pitanje?"].status == "failed"
        assert by_q["staro pitanje?"].error_message == "Review TTL expired"
        assert by_q["staro pitanje?"].retry_count == 3
        assert by_q["sveze pitanje?"].status == "review"
