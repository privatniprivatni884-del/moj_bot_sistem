import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.backfill_crossbot import run_backfill


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


async def mock_mine(template, window_days=7, db_cfg=None):
    return []


async def test_run_backfill_returns_stats(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("CROSS_BOT_ENABLED", "true")
    monkeypatch.setattr("src.father.selfimprove.backfill_crossbot.mine_patterns", mock_mine)
    monkeypatch.setattr(
        "src.father.selfimprove.backfill_crossbot.detect_missing_services", mock_mine
    )
    stats = await run_backfill(["frizer"], db_cfg=db_cfg)
    assert stats == {"frizer": {"patterns": 0, "missing_services": 0, "error": False}}
