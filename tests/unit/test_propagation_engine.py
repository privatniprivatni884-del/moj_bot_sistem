import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.propagation_engine import (
    _question_hash,
    propagate_kb_answer,
)
from src.models.child import Owner
from src.models.father import BotRegistry


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


def test_question_hash_deterministic():
    assert _question_hash("Koliko kosta sisanje?") == _question_hash("koliko kosta sisanje?")


async def test_propagate_to_opted_in_bots_only(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    async with sm() as session:
        session.add(Owner(telegram_id=1, name="A"))
        session.add(Owner(telegram_id=2, name="B"))
        session.add(
            BotRegistry(
                bot_id="src",
                token_encrypted="",
                owner_telegram_id=1,
                template="frizer",
                is_active=True,
                cross_learning_enabled=True,
            )
        )
        session.add(
            BotRegistry(
                bot_id="optout",
                token_encrypted="",
                owner_telegram_id=2,
                template="frizer",
                is_active=True,
                cross_learning_enabled=False,
            )
        )
        await session.commit()
    monkeypatch.setattr(
        "src.father.selfimprove.propagation_engine.get_sessionmaker", lambda _cfg: sm
    )
    res = await propagate_kb_answer(
        "src",
        "frizer",
        "Koliko kosta sisanje?",
        "1500 RSD",
        "price",
        "sr",
        db_cfg,
    )
    assert "optout" in res["skipped"]
    assert res["conflict"] is False
