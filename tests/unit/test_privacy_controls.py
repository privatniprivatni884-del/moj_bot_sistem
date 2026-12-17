import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.privacy_controls import (
    get_effective_privacy,
    grant_consent,
    revoke_consent,
)
from src.models.father import FATHER_SCHEMA, BotRegistry


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base
    engine = create_async_engine(tmp_db_path, echo=False)
    orig = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            orig[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        for t, s in orig.items():
            if t in Base.metadata.tables:
                Base.metadata.tables[t].schema = s


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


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
