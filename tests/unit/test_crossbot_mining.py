import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_mining import (
    _aggregate_questions,
    mine_patterns,
)
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, BotRegistry, QuestionLog


@pytest.fixture
def db_cfg():
    return DatabaseConfig(
        host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA
    )


def test_aggregate_groups_by_normalized_question():
    rows = [
        ("f1", "Koliko kosta sisanje?", "price", "sr"),
        ("f2", "koliko kosta sisanje?", "price", "sr"),
        ("f1", "gde se nalazite?", "location", "sr"),
    ]
    agg = _aggregate_questions(rows, min_occurrences=2, min_bots=2)
    # only "sisanje" passes min_occurrences=2 & min_bots=2
    assert len(agg) == 1
    key = next(iter(agg))
    assert len(agg[key]["bots"]) == 2


async def test_mine_patterns_creates_rows(sm, db_cfg, monkeypatch):
    async with sm() as session:
        session.add(Owner(telegram_id=1, name="A"))
        session.add(
            BotRegistry(
                bot_id="f1",
                token_encrypted="",
                owner_telegram_id=1,
                template="frizer",
                is_active=True,
            )
        )
        session.add(
            BotRegistry(
                bot_id="f2",
                token_encrypted="",
                owner_telegram_id=1,
                template="frizer",
                is_active=True,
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
        await session.commit()
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    monkeypatch.setenv("CROSS_BOT_MIN_OCCURRENCES", "2")
    monkeypatch.setattr("src.father.selfimprove.crossbot_mining.get_sessionmaker", lambda _cfg: sm)
    patterns = await mine_patterns("frizer", window_days=7, db_cfg=db_cfg)
    assert len(patterns) == 1
    assert patterns[0].occurrence_count == 2
    assert patterns[0].unique_bots == 2
