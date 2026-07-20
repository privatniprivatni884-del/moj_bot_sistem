# ruff: noqa: F821, F541
# TODO: Implement when SQLAlchemy/PostgreSQL sprint starts
# Draft — DatabaseConfig was moved, AsyncEngine import pending,
# f-string SQL in init_schema needs parameterization.

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

_engines: dict[str, "AsyncEngine"] = {}
_sessionmakers: dict[str, async_sessionmaker[AsyncSession]] = {}


def get_engine(cfg):
    if cfg.url not in _engines:
        engine = create_async_engine(cfg.url, echo=False, pool_size=5, max_overflow=10)
        _engines[cfg.url] = engine
    return _engines[cfg.url]


def get_sessionmaker(cfg) -> async_sessionmaker[AsyncSession]:
    if cfg.url not in _sessionmakers:
        engine = get_engine(cfg)
        _sessionmakers[cfg.url] = async_sessionmaker(engine, expire_on_commit=False)
    return _sessionmakers[cfg.url]


async def get_session(cfg) -> AsyncSession:
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        yield session


async def init_schema(engine, schema: str):
    async with engine.begin() as conn:
        await conn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        await conn.execute(f"SET search_path TO {schema}")


async def close_all():
    for engine in _engines.values():
        await engine.dispose()
    _engines.clear()
    _sessionmakers.clear()
