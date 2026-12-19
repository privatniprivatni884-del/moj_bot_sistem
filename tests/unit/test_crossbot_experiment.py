import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.crossbot_experiment import maybe_assign_experiment
from src.models.father import Experiment


@pytest.fixture
def db_cfg(tmp_db_path):
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.crossbot_experiment.get_sessionmaker", lambda _cfg: sm)

async def test_no_active_experiment_no_assignment(sm, db_cfg):
    # seed a DRAFT experiment (not running) -> should not assign
    async with sm() as session:
        session.add(Experiment(name="e", status="draft", variant_type="a/b"))
        await session.commit()
    assigned = await maybe_assign_experiment(db_cfg, "bot-1", "frizer", "propagated")
    assert assigned is False
