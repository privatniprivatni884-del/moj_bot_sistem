from __future__ import annotations

from sqlalchemy import event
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
    quoted = engine.dialect.identifier_preparer.quote_schema(schema)
    dbapi_conn.await_(dbapi_conn._connection.execute(f"SET search_path TO {quoted}"))


def get_engine(cfg: DatabaseConfig) -> AsyncEngine:
    key = _engine_key(cfg)
    if key not in _engines:
        engine = create_async_engine(cfg.url, echo=False, pool_size=5, max_overflow=10)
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


async def get_session(cfg: DatabaseConfig) -> AsyncSession:
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        yield session


async def init_schema(engine: AsyncEngine, schema: str) -> None:
    from sqlalchemy import text

    async with engine.begin() as conn:
        quoted = conn.dialect.identifier_preparer.quote_schema(schema)
        await conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted}"))
        await conn.execute(text(f"SET search_path TO {quoted}"))


async def close_all() -> None:
    for engine in _engines.values():
        await engine.dispose()
    _engines.clear()
    _sessionmakers.clear()


def get_godfather_sessionmaker(cfg: DatabaseConfig) -> async_sessionmaker[AsyncSession]:
    return get_sessionmaker(cfg)
