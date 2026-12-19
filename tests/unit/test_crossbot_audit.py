import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_audit import write_audit
from src.models.father import CrossBotAuditLog


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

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
