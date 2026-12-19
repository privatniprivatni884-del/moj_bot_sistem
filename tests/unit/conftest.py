from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.models.base import Base


def _declared_schema(cls) -> str | None:
    for klass in cls.__mro__:
        table_args = getattr(klass, "__table_args__", None)
        if isinstance(table_args, dict) and "schema" in table_args:
            return table_args["schema"]
        if isinstance(table_args, tuple):
            for entry in table_args:
                if isinstance(entry, dict) and "schema" in entry:
                    return entry["schema"]
    return None


def _canonical_schemas() -> dict[str, str]:
    return {
        mapper.local_table.name: schema
        for mapper in Base.registry.mappers
        if (schema := _declared_schema(mapper.class_))
    }


@pytest.fixture(autouse=True)
def _undo_integration_conftest_pollution():
    """Neutralise state tests/integration/conftest.py leaks into this session.

    That conftest rebinds src.database.get_sessionmaker and clears
    Base.metadata table schemas at *import* time, and restores neither. Both
    directories share one pytest process, so every unit test that followed ran
    against a single shared in-memory database and against schema-less tables.

    The schema damage is self-perpetuating: fixtures that save-and-restore via
    `if t.schema:` silently record nothing once the schemas are already gone,
    so no later fixture can put them back. The declarations in each model's
    __table_args__ are the surviving source of truth, so rebuild from those.

    However, we skip ALL father tables because the `sm` fixture manages their
    schemas (strips for SQLite, restores after). Restoring them here breaks
    tests that use the `sm` fixture.
    """
    import src.database as db_mod

    db_mod.get_sessionmaker = db_mod._REAL_GET_SESSIONMAKER
    father_prefixes = ("father.", "f_", "bot_", "cross_")
    father_tables = {"bot_registry", "bot_questions", "bot_answers", "bot_deployments", "bot_events"}
    for name, schema in _canonical_schemas().items():
        # Skip father tables - the sm fixture manages their schemas
        if name.startswith(father_prefixes) or name in father_tables:
            continue
        table = Base.metadata.tables.get(name)
        if table is not None:
            table.schema = schema
    yield


@pytest.fixture
async def sm(tmp_db_path, monkeypatch):
    from src.config import DatabaseConfig
    from src.database import _engine_key, _engines, _sessionmakers

    engine = create_async_engine(tmp_db_path, echo=False)
    # Use the same key format as _engine_key() to ensure cache lookup works
    test_cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="", url_override=tmp_db_path)
    key = _engine_key(test_cfg)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    tbl = Base.metadata.tables.get('father.bot_registry')
    if tbl is None:
        tbl = Base.metadata.tables.get('bot_registry')
    schema_val = tbl.schema if tbl is not None else 'NOT FOUND'
    print(f"[SM FIXTURE] After stripping: bot_registry schema = {schema_val}")
    try:
        async with engine.begin() as conn:
            # Use checkfirst=True (default) and catch "table already exists"
            # which can happen if multiple fixtures try to create tables on same DB
            try:
                await conn.run_sync(Base.metadata.create_all, checkfirst=True)
            except Exception as e:
                # Ignore "table already exists" errors which can occur if
                # create_all is called multiple times on the same database
                if "already exists" not in str(e).lower():
                    raise
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        # Register in global cache so get_sessionmaker(db_cfg) uses this engine
        _engines[key] = engine
        _sessionmakers[key] = _sm
        # Also patch get_engine to return our engine for any cache misses
        monkeypatch.setattr("src.database.get_engine", lambda cfg: engine)
        yield _sm
    finally:
        await engine.dispose()
        _engines.pop(key, None)
        _sessionmakers.pop(key, None)
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture(autouse=True)
def _no_network_currency(monkeypatch):
    async def _no_rate(*args, **kwargs):
        return None

    from src.services import currency as currency_mod

    monkeypatch.setattr(currency_mod, "_fetch_live_rate", _no_rate)
    currency_mod._RATE_CACHE.clear()
    yield
    currency_mod._RATE_CACHE.clear()
