from __future__ import annotations

from contextlib import asynccontextmanager

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.config import DatabaseConfig

_engines: dict[str, AsyncEngine] = {}
_sessionmakers: dict[str, async_sessionmaker[AsyncSession]] = {}


def _engine_key(cfg: DatabaseConfig) -> str:
    return f"{cfg.url}|{cfg.db_schema}"


def _set_connect_search_path(dbapi_conn, engine: AsyncEngine, schema: str) -> None:
    if engine.dialect.name == "sqlite":
        return
    quoted = engine.dialect.identifier_preparer.quote_schema(schema)
    try:
        dbapi_conn.await_(dbapi_conn._connection.execute(f"SET search_path TO {quoted}"))
    except Exception:
        # Schema may not exist yet (e.g., during init_schema). Fall back to public.
        try:
            dbapi_conn.await_(dbapi_conn._connection.execute("SET search_path TO public"))
        except Exception:
            pass


def get_engine(cfg: DatabaseConfig) -> AsyncEngine:
    key = _engine_key(cfg)
    if key not in _engines:
        engine_args = {}
        if not cfg.url.startswith("sqlite"):
            engine_args = {"pool_size": 5, "max_overflow": 10}
        engine = create_async_engine(cfg.url, echo=False, **engine_args)
        engine_schema = cfg.db_schema

        @event.listens_for(engine.sync_engine, "connect")
        def _apply_search_path(dbapi_conn, connection_record):
            _set_connect_search_path(dbapi_conn, engine, engine_schema)

        _engines[key] = engine
    return _engines[key]


def get_sessionmaker(cfg: DatabaseConfig) -> async_sessionmaker[AsyncSession]:
    key = _engine_key(cfg)
    if key not in _sessionmakers:
        engine = get_engine(cfg)
        _sessionmakers[key] = async_sessionmaker(engine, expire_on_commit=False)
    return _sessionmakers[key]


# Pristine reference. tests/integration/conftest.py rebinds the module attribute
# at import time and never restores it, which leaks into tests/unit. Anchoring
# the original here is what lets a unit test put it back.
_REAL_GET_SESSIONMAKER = get_sessionmaker


async def get_session(cfg: DatabaseConfig) -> AsyncSession:
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        yield session


def bot_schema_name(bot_id: str) -> str:
    """bot_id → DB schema ime (debt-sweep Task 8 — jedini izvor za
    `replace("-", "_")` konverziju koja je bila inline na više mjesta)."""
    return bot_id.replace("-", "_")


@asynccontextmanager
async def child_session(db_cfg: DatabaseConfig, bot_id: str):
    engine = get_engine(db_cfg)
    sm = get_sessionmaker(db_cfg)
    if engine.dialect.name == "sqlite":
        async with sm() as session:
            yield session
        return
    preparer = engine.dialect.identifier_preparer
    quoted_schema = preparer.quote_schema(bot_schema_name(bot_id))
    quoted_father = preparer.quote_schema(db_cfg.db_schema)
    async with sm() as session:
        await session.execute(text(f"SET search_path TO {quoted_schema}"))
        try:
            yield session
        except Exception:
            # Transaction is aborted, rollback before resetting search_path
            await session.rollback()
            raise
        finally:
            try:
                await session.execute(text(f"SET search_path TO {quoted_father}"))
            except Exception:
                # Ignore errors resetting search_path (e.g. transaction aborted)
                await session.rollback()


async def init_schema(engine: AsyncEngine, schema: str) -> None:
    from sqlalchemy import text

    async with engine.begin() as conn:
        quoted = conn.dialect.identifier_preparer.quote_schema(schema)
        await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted}"))
        await conn.execute(text(f"SET search_path TO {quoted}"))


async def drop_recurring_rule_appointment_id(conn, schema: str) -> None:
    if conn.dialect.name != "postgresql":
        return
    quoted = conn.dialect.identifier_preparer.quote_schema(schema)
    constraint = "recurring_rules_appointment_id_fkey"
    exists = await conn.scalar(
        text(
            "SELECT 1 FROM pg_constraint c"
            " JOIN pg_namespace n ON n.oid = c.connamespace"
            " WHERE n.nspname = :schema AND c.conname = :name"
        ),
        {"schema": schema, "name": constraint},
    )
    if exists:
        await conn.execute(
            text(
                f"ALTER TABLE {quoted}.recurring_rules"
                f" DROP CONSTRAINT {constraint}"
            )
        )
    column_exists = await conn.scalar(
        text(
            "SELECT 1 FROM information_schema.columns"
            " WHERE table_schema = :schema AND table_name = 'recurring_rules'"
            " AND column_name = 'appointment_id'"
        ),
        {"schema": schema},
    )
    if column_exists:
        await conn.execute(
            text(f"ALTER TABLE {quoted}.recurring_rules DROP COLUMN appointment_id")
        )


async def close_all() -> None:
    for engine in _engines.values():
        await engine.dispose()
    _engines.clear()
    _sessionmakers.clear()


def get_godfather_sessionmaker(cfg: DatabaseConfig) -> async_sessionmaker[AsyncSession]:
    return get_sessionmaker(cfg)
