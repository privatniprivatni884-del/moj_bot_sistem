from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from src.config import DatabaseConfig

_engines: dict[str, AsyncEngine] = {}
_sessionmakers: dict[str, async_sessionmaker[AsyncSession]] = {}


def get_engine(cfg: DatabaseConfig) -> AsyncEngine:
    if cfg.url not in _engines:
        engine = create_async_engine(cfg.url, echo=False, pool_size=5, max_overflow=10)
        _engines[cfg.url] = engine
    return _engines[cfg.url]


def get_sessionmaker(cfg: DatabaseConfig) -> async_sessionmaker[AsyncSession]:
    if cfg.url not in _sessionmakers:
        engine = get_engine(cfg)
        _sessionmakers[cfg.url] = async_sessionmaker(engine, expire_on_commit=False)
    return _sessionmakers[cfg.url]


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
