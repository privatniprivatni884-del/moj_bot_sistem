import pytest

import src.database as database
from src.father.selfimprove import model_registry


@pytest.fixture
def fake_sm(monkeypatch):
    rows = []

    class FakeScalars:
        def __init__(self, items):
            self._items = items

        def all(self):
            return list(self._items)

    class FakeScaleResult:
        def __init__(self, items):
            self._items = items

        def scalars(self):
            return FakeScalars(self._items)

        def scalar_one_or_none(self):
            return self._items[0] if self._items else None

    class S:
        def __init__(self):
            self.added = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, stmt):
            return FakeScaleResult(rows)

        def add(self, o):
            rows.append(o)

        async def commit(self):
            pass

        async def flush(self):
            pass

    class SM:
        def __call__(self):
            return S()

    fake = SM()
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: fake)
    return rows


async def test_default_models(fake_sm):
    m = await model_registry.get_active_models(None)
    assert m == model_registry.DEFAULT_MODELS


async def test_registry_override(fake_sm):
    await model_registry.upsert_model(None, "gpt-4o-mini", provider="openai", cost_per_1k_input=0.0001)
    m = await model_registry.get_active_models(None)
    assert "gpt-4o-mini" in m


async def test_fallback_chain_default(fake_sm):
    chain = await model_registry.get_fallback_chain(None, "frizer", "booking")
    assert chain == model_registry.DEFAULT_MODELS
