
import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.proactive_kb import _get_bot_config
from src.models.child import Owner
from src.models.father import ProactiveKBConfig


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


async def _seed(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        session.add(ProactiveKBConfig(
            bot_id="bot-1", config={"threshold": 5}, enabled=True,
        ))
        await session.commit()


async def test_get_bot_config_returns_json(sm, db_cfg):
    await _seed(sm)
    async with sm() as session:
        cfg = await _get_bot_config("bot-1", session)
    assert cfg == {"threshold": 5}


async def test_get_bot_config_missing_is_empty(sm, db_cfg):
    async with sm() as session:
        cfg = await _get_bot_config("nema-bota", session)
    assert cfg == {}


async def test_get_bot_config_disabled_returns_empty(sm, db_cfg):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        session.add(ProactiveKBConfig(
            bot_id="bot-disabled", config={"threshold": 5}, enabled=False,
        ))
        await session.commit()

    async with sm() as session:
        cfg = await _get_bot_config("bot-disabled", session)
    assert cfg == {}
