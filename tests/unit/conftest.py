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
    """
    Create a test database with proper SQLite schema support.

    SQLite doesn't support schemas natively, so we create separate database files
    for each schema (main, father, godfather) and attach them.
    This mirrors the approach used in test_orchestrator_health.py and other fixtures.
    """
    from pathlib import Path

    from sqlalchemy import event, text

    from src.config import DatabaseConfig
    from src.database import _engine_key, _engines, _sessionmakers

    # tmp_db_path is like "sqlite+aiosqlite:///tmp/.../test.db"
    # Extract the directory and create separate files for each schema
    main_url = tmp_db_path
    main_path_str = tmp_db_path.replace("sqlite+aiosqlite:///", "")
    main_path = Path(main_path_str)
    test_dir = main_path.parent
    father_path = test_dir / "father.db"
    godfather_path = test_dir / "godfather.db"

    engine = create_async_engine(main_url, echo=False)

    # Attach father and godfather databases
    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
        cur.close()

    # Use the same key format as _engine_key() to ensure cache lookup works
    test_cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="", url_override=main_url)
    key = _engine_key(test_cfg)

    try:
        async with engine.begin() as conn:
            # Create all tables with their schemas intact
            await conn.run_sync(Base.metadata.create_all, checkfirst=True)
            # Verify father schema tables are created in attached database
            await conn.execute(text("SELECT 1 FROM father.bot_registry LIMIT 1"))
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


@pytest.fixture(autouse=True)
def _no_network_currency(monkeypatch):
    async def _no_rate(*args, **kwargs):
        return None

    from src.services import currency as currency_mod

    monkeypatch.setattr(currency_mod, "_fetch_live_rate", _no_rate)
    currency_mod._RATE_CACHE.clear()
    yield
    currency_mod._RATE_CACHE.clear()
