import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.missing_service_detector import (
    detect_missing_services,
    extract_service_request,
)
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, BotRegistry


@pytest.fixture
def db_cfg():
    return DatabaseConfig(
        host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA
    )


def test_extract_service_request_price_intent():
    name = extract_service_request("price", "Koliko kosta braid?")
    assert name == "braid"


def test_extract_service_request_non_price_returns_none():
    assert extract_service_request("location", "gde se nalazite?") is None
    assert extract_service_request("price", "") is None


async def test_detect_missing_services(sm, db_cfg, monkeypatch):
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
    monkeypatch.setattr(
        "src.father.selfimprove.missing_service_detector.get_sessionmaker", lambda _cfg: sm
    )
    candidates = await detect_missing_services("frizer", window_days=30, db_cfg=db_cfg)
    assert isinstance(candidates, list)
