import pytest

import src.database as database
from src.father.selfimprove.prompt_versioning import (
    hash_prompt,
)


@pytest.fixture
def fake_sm(monkeypatch):
    store = {}
    class S:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def execute(self, stmt): return type("R", (), {"scalar_one_or_none": lambda: store.get("active")})()
        def add(self, o): store["last_added"] = o
        async def commit(self): pass
        async def flush(self): pass
    class SM:
        def __call__(self): return S()
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: SM())
    return store

def test_hash_deterministic():
    assert hash_prompt("abc") == hash_prompt("abc")
    assert hash_prompt("abc") != hash_prompt("abd")
    assert len(hash_prompt("hello")) == 64
