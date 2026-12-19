import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.cross_template import (
    activate_bridge_canary,
    build_template_bridges,
)
from src.models.father import BotRegistry, CrossBotKBEntry, CrossTemplateBridge


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.cross_template.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setenv("CROSS_BOT_CROSS_TEMPLATE", "true")
    monkeypatch.setenv("CROSS_BOT_TEMPLATE_SIMILARITY", "0.5")

async def test_build_and_canary(sm, db_cfg):
    async with sm() as session:
        for t in ("frizer", "berberin"):
            session.add(BotRegistry(bot_id=f"b-{t}", token_encrypted="t",
                                    owner_telegram_id=1, template=t, is_active=True,
                                    industry_category="beauty", cross_template_enabled=True))
        # Add similar KB entries to both templates
        for t in ("frizer", "berberin"):
            for q, a in [("koliko kosta bojenje", "1200 RSD"),
                         ("koliko traje bojenje", "45 min"),
                         ("ima li parking", "da, besplatno")]:
                session.add(CrossBotKBEntry(template=t, question_hash=f"h-{q}",
                                           question_text=q, answer_text=a,
                                           intent="price", language="sr", source_bot_id=f"b-{t}"))
        await session.commit()
    await build_template_bridges(db_cfg)
    async with sm() as session:
        bridges = (await session.execute(
            __import__("sqlalchemy").select(CrossTemplateBridge))).scalars().all()
    assert len(bridges) == 1
    out = await activate_bridge_canary(db_cfg, bridges[0].id)
    assert out["status"] == "canary"
