from __future__ import annotations

import pytest
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from src.models.base import Base


# Register JSONB -> JSON compilation for SQLite (needed for all tests)
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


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


# Patch father models to remove schema for SQLite testing
# This must run before any test imports the models
@pytest.fixture(scope="session", autouse=True)
def _patch_father_models_for_sqlite():
    """Patch father models to use schema=None for SQLite testing.

    This runs once per session before any tests import the models.
    """
    import src.models.father as father_models
    for name in dir(father_models):
        obj = getattr(father_models, name)
        if isinstance(obj, type) and hasattr(obj, '__table__'):
            if hasattr(obj.__table__, 'schema'):
                obj.__table__.schema = None
                obj.__table__.fullname = obj.__table__.name
            print(f"[SESSION PATCH] Stripped schema from {name}")


@pytest.fixture
async def sm():
    # Use schema_translate_map to map 'father' and 'godfather' schemas to None for SQLite
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        echo=False,
        execution_options={"schema_translate_map": {"father": None, "godfather": None}}
    )
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
            print(f"[SM FIXTURE] Stripped schema from {t.name}: was {original_schemas[t.name]}")
    tbl = Base.metadata.tables.get('father.bot_registry')
    if tbl is None:
        tbl = Base.metadata.tables.get('bot_registry')
    schema_val = tbl.schema if tbl is not None else 'NOT FOUND'
    print(f"[SM FIXTURE] After stripping: bot_registry schema = {schema_val}")
    print(f"[SM FIXTURE] f_experiments schema = {Base.metadata.tables.get('father.f_experiments', Base.metadata.tables.get('f_experiments')).schema}")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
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
