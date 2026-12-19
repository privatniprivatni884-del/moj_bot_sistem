import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.ml_conflict_resolver import (
    persist_resolution_outcome,
)
from src.models.father import ConflictResolutionTraining, CrossBotConflict


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.ml_conflict_resolver.get_sessionmaker", lambda _cfg: sm)

async def test_persist_auto_outcome(sm, db_cfg):
    conflict = CrossBotConflict(template="frizer", question_hash="h", question_text="q",
                                conflicting_answers='["a","b"]', resolution="pending")
    await persist_resolution_outcome(db_cfg, conflict, resolution="auto", answer="a")
    async with sm() as session:
        from sqlalchemy import select
        rows = (await session.execute(select(ConflictResolutionTraining))).scalars().all()
    assert len(rows) == 1
    assert rows[0].resolution == "auto"
