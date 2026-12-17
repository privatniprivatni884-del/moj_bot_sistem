import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_audit import write_audit
from src.models.father import FATHER_SCHEMA, CrossBotAuditLog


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
    monkeypatch.setattr("src.father.selfimprove.crossbot_audit.get_sessionmaker", lambda _cfg: sm)


async def test_write_audit_persists_before_after(sm):
    await write_audit(actor_type="owner", actor_id="owner-1", action="privacy_changed",
                      entity_type="privacy_control", bot_id="bot-1", template="frizer",
                      before={"enabled": True}, after={"enabled": False}, reason="revoked")
    async with sm() as session:
        rows = (await session.execute(select(CrossBotAuditLog))).scalars().all()
    assert len(rows) == 1
    assert rows[0].action == "privacy_changed"
    assert rows[0].before == {"enabled": True}
    assert rows[0].after == {"enabled": False}
