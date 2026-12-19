from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.hooks import run_fallback_detection
from src.father.selfimprove.proactive_kb import enqueue_proactive_kb
from src.models.child import Owner
from src.models.father import BotRegistry, ProactiveKBQueue


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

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
