from datetime import datetime, timedelta, timezone

import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.missing_service_detector import (
    detect_missing_services,
    extract_service_request,
)
from src.models.child import Owner
from src.models.father import BotRegistry, QuestionLog


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


def test_extract_service_request_price_intent():
    name = extract_service_request("price", "Koliko kosta braid?")
    assert name == "braid"


def test_extract_service_request_non_price_returns_none():
    assert extract_service_request("location", "gde se nalazite?") is None
    assert extract_service_request("price", "") is None


async def _seed_bots(sm) -> None:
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
        await session.commit()


async def test_detect_missing_services_excludes_old_questions(sm, db_cfg, monkeypatch):
    await _seed_bots(sm)
    old = datetime.now(timezone.utc) - timedelta(days=60)
    async with sm() as session:
        session.add(
            QuestionLog(
                bot_id="f1",
                question_text="Koliko kosta braid?",
                detected_intent="price",
                created_at=old,
            )
        )
        session.add(
            QuestionLog(
                bot_id="f2",
                question_text="Koliko kosta braid?",
                detected_intent="price",
                created_at=old,
            )
        )
        await session.commit()
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    monkeypatch.setenv("CROSS_BOT_MIN_REQUESTS_MISSING", "2")
    monkeypatch.setattr(
        "src.father.selfimprove.missing_service_detector.get_sessionmaker", lambda _cfg: sm
    )
    candidates = await detect_missing_services("frizer", window_days=30, db_cfg=db_cfg)
    assert candidates == []


async def test_detect_missing_services_counts_new_questions(sm, db_cfg, monkeypatch):
    await _seed_bots(sm)
    async with sm() as session:
        session.add(
            QuestionLog(
                bot_id="f1",
                question_text="Koliko kosta braid?",
                detected_intent="price",
                created_at=datetime.now(timezone.utc),
            )
        )
        session.add(
            QuestionLog(
                bot_id="f2",
                question_text="Koliko kosta braid?",
                detected_intent="price",
                created_at=datetime.now(timezone.utc),
            )
        )
        await session.commit()
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    monkeypatch.setenv("CROSS_BOT_MIN_REQUESTS_MISSING", "2")
    monkeypatch.setattr(
        "src.father.selfimprove.missing_service_detector.get_sessionmaker", lambda _cfg: sm
    )
    candidates = await detect_missing_services("frizer", window_days=30, db_cfg=db_cfg)
    assert len(candidates) == 1
    assert candidates[0].normalized_name == "braid"
