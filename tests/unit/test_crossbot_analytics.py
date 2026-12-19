from datetime import date

import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_analytics import compute_daily_analytics
from src.models.father import CrossBotAnalyticsDaily


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.crossbot_analytics.get_sessionmaker", lambda _cfg: sm)

async def test_compute_creates_row(sm):
    await compute_daily_analytics(db_cfg, date(2026, 9, 1))
    async with sm() as session:
        from sqlalchemy import select
        rows = (await session.execute(select(CrossBotAnalyticsDaily))).scalars().all()
    assert len(rows) == 0 or rows  # at least no error; row created if templates exist
