import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_mining import mine_patterns
from src.father.selfimprove.missing_service_detector import detect_missing_services
from src.father.selfimprove.propagation_engine import propagate_kb_answer
from src.models.child import Owner
from src.models.father import BotRegistry, QuestionLog


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


@pytest.fixture(autouse=True)
def _enable(monkeypatch, sm):
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    monkeypatch.setenv("CROSS_BOT_MIN_OCCURRENCES", "2")
    monkeypatch.setenv("CROSS_BOT_MIN_BOTS", "2")
    monkeypatch.setenv("CROSS_BOT_MIN_REQUESTS_MISSING", "2")
    monkeypatch.setattr("src.father.selfimprove.crossbot_mining.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr(
        "src.father.selfimprove.missing_service_detector.get_sessionmaker", lambda _cfg: sm
    )
    monkeypatch.setattr(
        "src.father.selfimprove.propagation_engine.get_sessionmaker", lambda _cfg: sm
    )


async def test_full_pipeline(sm, db_cfg):
    async with sm() as session:
        session.add(Owner(telegram_id=1, name="A"))
        session.add(Owner(telegram_id=2, name="B"))
        session.add(
            BotRegistry(
                bot_id="f1",
                token_encrypted="",
                owner_telegram_id=1,
                template="frizer",
                is_active=True,
                cross_learning_enabled=True,
            )
        )
        session.add(
            BotRegistry(
                bot_id="f2",
                token_encrypted="",
                owner_telegram_id=2,
                template="frizer",
                is_active=True,
                cross_learning_enabled=True,
            )
        )
        session.add(
            QuestionLog(
                bot_id="f1",
                question_text="Koliko kosta sisanje?",
                detected_intent="price",
                language="sr",
            )
        )
        session.add(
            QuestionLog(
                bot_id="f2",
                question_text="koliko kosta sisanje?",
                detected_intent="price",
                language="sr",
            )
        )
        session.add(
            QuestionLog(
                bot_id="f1",
                question_text="Koliko kosta braid?",
                detected_intent="price",
                language="sr",
            )
        )
        session.add(
            QuestionLog(
                bot_id="f2",
                question_text="koliko kosta braid?",
                detected_intent="price",
                language="sr",
            )
        )
        await session.commit()

    patterns = await mine_patterns("frizer", window_days=7, db_cfg=db_cfg)
    assert len(patterns) >= 2

    missing = await detect_missing_services("frizer", window_days=30, db_cfg=db_cfg)
    # at least braid should be a missing candidate (no Service rows)
    assert any(c.service_name.lower() == "braid" for c in missing)

    res = await propagate_kb_answer(
        "f1", "frizer", "Koliko kosta sisanje?", "1500 RSD", "price", "sr", db_cfg
    )
    assert "f2" in res["propagated_to"]
