from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.hooks import run_fallback_detection
from src.father.selfimprove.proactive_kb import enqueue_proactive_kb
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, BotRegistry, ProactiveKBQueue


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base
    engine = create_async_engine(tmp_db_path, echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.routes.fallback.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.counter.get_sessionmaker", lambda _cfg: sm)


async def _seed_registry(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        session.add(BotRegistry(
            bot_id="bot-1", token_encrypted="tok", owner_telegram_id=123,
            template="frizer", is_active=True,
        ))
        await session.commit()


async def test_enqueue_stores_template(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "1")
    await _seed_registry(sm)
    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", 3, db_cfg, template="frizer")
    async with sm() as session:
        row = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert row.template == "frizer"


async def test_hook_passes_template_from_registry(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "1")
    await _seed_registry(sm)
    monkeypatch.setattr("src.father.selfimprove.hooks.get_sessionmaker", lambda _cfg: sm)
    import src.father.selfimprove.proposals as proposals_module
    monkeypatch.setattr(proposals_module, "create_or_bump_proposal", AsyncMock(return_value=None))
    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb_pipeline._get_business_context", fake_get_context)

    await run_fallback_detection("bot-1", "koliko kosta sisanje?", "context", db_cfg)

    async with sm() as session:
        rows = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        assert len(rows) >= 1
        assert rows[0].template == "frizer"
