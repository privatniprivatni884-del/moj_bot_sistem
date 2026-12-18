import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_rate_limit import acquire_slot
from src.models.father import FATHER_SCHEMA


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.crossbot_rate_limit.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setenv("CROSS_BOT_RATE_PER_BOT_DAY", "2")
    monkeypatch.setenv("CROSS_BOT_RATE_TEMPLATE_DAY", "100")

async def test_slot_exhausted_after_budget(sm, db_cfg):
    assert await acquire_slot(db_cfg, "bot-1", "frizer") is True
    assert await acquire_slot(db_cfg, "bot-1", "frizer") is True
    assert await acquire_slot(db_cfg, "bot-1", "frizer") is False
