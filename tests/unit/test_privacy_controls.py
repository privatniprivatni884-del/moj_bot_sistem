import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.privacy_controls import (
    get_effective_privacy,
    grant_consent,
    revoke_consent,
)
from src.models.father import BotRegistry


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.privacy_controls.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setenv("CROSS_BOT_PRIVACY_DEFAULT", "false")

async def test_default_opt_out_without_consent(sm, db_cfg):
    async with sm() as session:
        session.add(BotRegistry(
            bot_id="bot-1", token_encrypted="tok", owner_telegram_id=1,
            template="frizer", is_active=True, cross_learning_enabled=False,
        ))
        await session.commit()
    assert await get_effective_privacy("bot-1", "kb_propagation", db_cfg) is False

async def test_grant_then_effective_opt_in(sm, db_cfg):
    async with sm() as session:
        session.add(BotRegistry(
            bot_id="bot-1", token_encrypted="tok", owner_telegram_id=1,
            template="frizer", is_active=True, cross_learning_enabled=True,
        ))
        await session.commit()
    await grant_consent(db_cfg, "bot-1", "kb_propagation", changed_by="owner-1")
    assert await get_effective_privacy("bot-1", "kb_propagation", db_cfg) is True

async def test_revoke_disables(sm, db_cfg):
    async with sm() as session:
        session.add(BotRegistry(bot_id="bot-1", token_encrypted="tok",
                                owner_telegram_id=1, template="frizer", is_active=True))
        await session.commit()
    await grant_consent(db_cfg, "bot-1", "kb_propagation", changed_by="owner-1")
    await revoke_consent(db_cfg, "bot-1", "kb_propagation", changed_by="owner-1")
    assert await get_effective_privacy("bot-1", "kb_propagation", db_cfg) is False
