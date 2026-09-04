import pytest

import src.database as database
from src.father.selfimprove import optimizer_config


@pytest.fixture
def mock_sm(monkeypatch):
    class FakeSession:
        def __init__(self, store):
            self.store = store

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, stmt):
            # naive: find row by key+scope
            key = (
                stmt._where_criteria[0].right.value
                if stmt._where_criteria
                else None
            )
            return type("R", (), {"scalar_one_or_none": lambda *a: self.store.get(key)})()

    class FakeSM:
        def __init__(self):
            self.store = {}

        def __call__(self):
            return FakeSession(self.store)

    fake = FakeSM()
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: fake)
    return fake


async def test_get_optimizer_config_default(mock_sm):
    optimizer_config.invalidate_config_cache()
    assert await optimizer_config.get_optimizer_config(
        None, "reward_weights", default={"quality": 0.5}
    ) == {"quality": 0.5}
