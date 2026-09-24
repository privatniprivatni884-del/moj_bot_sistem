"""Tests for golden_set_metadata service layer."""
import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from src.models.base import Base
import src.models.father  # noqa: F401  (populates Base.metadata)
from src.models.father import GoldenSetMetadata


def test_model_registers_schema_less_for_fk_resolution():
    """GoldenSetMetadata must register schema-less so FKs to
    f_golden_set_metadata.id resolve in SQLite test DB (convention:
    f_experiments / f_optimizer_change_proposals)."""
    assert "f_golden_set_metadata" in Base.metadata.tables
    assert Base.metadata.tables["f_golden_set_metadata"].name == "f_golden_set_metadata"


class MockSession:
    def __init__(self, store):
        self.store = store

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, model, ident):
        return self.store.get(f"{model.__tablename__}:{ident}")

    async def execute(self, stmt):
        stmt_str = str(stmt).lower()
        print(f"EXECUTE: {stmt_str[:200]}")
        if "f_golden_set_metadata" in stmt_str:
            where_idx = stmt_str.find("where") if "where" in stmt_str else -1
            where_clause = stmt_str[where_idx:] if where_idx != -1 else ""
            has_name = "name =" in where_clause
            has_version = "version =" in where_clause
            has_is_active = "is_active" in where_clause
            has_desc = "version desc" in stmt_str
            if "select" not in stmt_str:
                pass
            elif has_name and has_version:
                # Get by name and version (WHERE name AND version)
                m = MagicMock()
                m.scalar_one_or_none.return_value = self.store.get("by_name_version")
                return m
            elif has_name and has_is_active and has_desc:
                # resolve latest active version for name (scalar_one_or_none)
                items = self.store.get("by_name_active", [])
                active_items = [item for item in items if getattr(item, 'is_active', True)]
                m = MagicMock()
                m.scalar_one_or_none.return_value = active_items[0] if active_items else None
                return m
            elif has_name:
                # get_versions / list by name -> scalars().all()
                items = self.store.get("by_name_active", [])
                m = MagicMock()
                m.scalars.return_value.all.return_value = items
                return m
            elif has_is_active:
                # list with active_only=True (WHERE is_active IS true) -> scalars().all()
                items = self.store.get("all", [])
                filtered = [item for item in items if getattr(item, 'is_active', True)]
                m = MagicMock()
                m.scalars.return_value.all.return_value = filtered
                return m
            elif self.store.get("all") is not None:
                # select all without filter -> scalars().all()
                m = MagicMock()
                m.scalars.return_value.all.return_value = self.store.get("all", [])
                return m
        m = MagicMock()
        m.scalar_one_or_none.return_value = None
        m.scalar.return_value = 0
        m.scalars.return_value.all.return_value = []
        return m

    def add(self, obj):
        pass

    async def commit(self):
        pass

    async def refresh(self, obj):
        pass


class MockSM:
    def __init__(self, store):
        self.store = store

    def __call__(self):
        print(f"MockSM called, store keys: {list(self.store.keys())}")
        return MockSession(self.store)


@pytest.mark.asyncio
async def test_create_golden_set_version(monkeypatch):
    import src.database as database
    from src.father.selfimprove.golden_set_metadata import create_golden_set_version
    from src.models.father import GoldenSetMetadata

    store = {}

    class MockSessionCreate:
        def __init__(self, store):
            self.store = store
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def execute(self, stmt): return MagicMock(scalar_one_or_none=lambda: None, scalar=lambda: 0, scalars=lambda: MagicMock(all=lambda: []))
        def add(self, obj): pass
        async def commit(self): pass
        async def refresh(self, obj): pass

    class MockSMCreate:
        def __init__(self, store): self.store = store
        def __call__(self): return MockSessionCreate(self.store)

    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: MockSMCreate(store))

    from src.father.selfimprove.golden_set_metadata import create_golden_set_version
    obj = await create_golden_set_version(None, "test_set", "1.0.0", "desc", {"tag": "val"}, "author")
    assert obj.name == "test_set"
    assert obj.version == "1.0.0"
    assert obj.description == "desc"
    assert obj.tags == {"tag": "val"}
    assert obj.author == "author"
    assert obj.is_active is True


@pytest.mark.asyncio
async def test_get_golden_set_metadata(monkeypatch):
    import src.database as database
    from src.models.father import GoldenSetMetadata

    store = {"by_name_version": GoldenSetMetadata(
        id=1, name="test", version="1.0.0", description="d", tags={}, author="sys",
        is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc)
    )}
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: MockSM(store))

    from src.father.selfimprove.golden_set_metadata import get_golden_set_metadata
    obj = await get_golden_set_metadata(None, "test", "1.0.0")
    assert obj is not None
    assert obj.name == "test"
    assert obj.version == "1.0.0"


@pytest.mark.asyncio
async def test_list_golden_set_metadata(monkeypatch):
    import src.database as database
    from src.models.father import GoldenSetMetadata
    from src.father.selfimprove.golden_set_metadata import list_golden_set_metadata

    store = {}
    g1 = GoldenSetMetadata(id=1, name="a", version="1.0.0", is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    g2 = GoldenSetMetadata(id=2, name="b", version="1.0.0", is_active=False, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    store["all"] = [g1, g2]
    store["by_name_active"] = [g1]

    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: MockSM(store))

    from src.father.selfimprove.golden_set_metadata import list_golden_set_metadata
    # Default active_only=True -> only active items returned
    items = await list_golden_set_metadata(None)
    print(f"list_golden_set_metadata returned: {items}, type: {type(items)}")
    assert len(items) == 1
    assert items[0].name == "a"

    items = await list_golden_set_metadata(None, active_only=True)
    assert len(items) == 1
    assert items[0].name == "a"

    items = await list_golden_set_metadata(None, active_only=False)
    assert len(items) == 2

    items = await list_golden_set_metadata(None, name="a")
    assert len(items) == 1
    assert items[0].name == "a"


@pytest.mark.asyncio
async def test_get_golden_set_versions(monkeypatch):
    import src.database as database
    from src.models.father import GoldenSetMetadata

    store = {}
    g1 = GoldenSetMetadata(id=1, name="test", version="1.0.0", is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    g2 = GoldenSetMetadata(id=2, name="test", version="2.0.0", is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    store["by_name_active"] = [g2, g1]

    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: MockSM(store))

    from src.father.selfimprove.golden_set_metadata import get_golden_set_versions
    items = await get_golden_set_versions(None, "test")
    print(f"get_golden_set_versions returned: {items}, type: {type(items)}, len: {len(items) if hasattr(items, '__len__') else 'N/A'}")
    assert len(items) == 2
    assert items[0].version == "2.0.0"
    assert items[1].version == "1.0.0"


@pytest.mark.asyncio
async def test_resolve_golden_set_version_id_explicit(monkeypatch):
    import src.database as database
    from src.models.father import GoldenSetMetadata

    store = {"f_golden_set_metadata:5": GoldenSetMetadata(id=5, name="test", version="2.0.0", is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))}

    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: MockSM(store))

    from src.father.selfimprove.golden_set_metadata import resolve_golden_set_version_id
    version_id = await resolve_golden_set_version_id(None, "test", version_id=5)
    assert version_id == 5


@pytest.mark.asyncio
async def test_resolve_golden_set_version_id_latest_active(monkeypatch):
    import src.database as database
    from src.models.father import GoldenSetMetadata

    store = {"by_name_active": [
        GoldenSetMetadata(id=3, name="test", version="2.0.0", is_active=True, created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc))
    ]}

    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: MockSM(store))

    from src.father.selfimprove.golden_set_metadata import resolve_golden_set_version_id
    version_id = await resolve_golden_set_version_id(None, "test", version_id=None)
    print(f"resolve_golden_set_version_id returned: {version_id}")
    assert version_id == 3
