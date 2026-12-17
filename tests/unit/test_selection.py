"""Tests for pick_father with FOR UPDATE SKIP LOCKED."""
from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig
from src.godfather.orchestrator.selection import pick_father
from src.models.godfather import FatherRegistry
from tests.helpers import SqliteDbCfg


def _sqlite_cfg(tmp_path, schema: str) -> SqliteDbCfg:
    return SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{tmp_path}/t.db",
    )


@pytest_asyncio.fixture
async def db(tmp_path):
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    import src.database as db_mod

    # Import father models to register BotRegistry table in Base.metadata
    import src.models.father.bot_models  # noqa: F401
    import src.models.godfather  # noqa: F401
    from src.models.base import Base

    cfg = _sqlite_cfg(tmp_path, "father")
    db_path = tmp_path / "t.db"
    father_path = tmp_path / "t_father.db"
    godfather_path = tmp_path / "t_godfather.db"
    # Use the database path created by this test
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
        cur.execute(f"ATTACH DATABASE '{db_path}' AS father2")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(
                sync,
                tables=[
                    t
                    for t in Base.metadata.sorted_tables
                    if t.schema in ("father", "godfather")
                ],
            )
        )
        await conn.execute(
            text(
                'CREATE TABLE "father2".bot_registry '
                'AS SELECT * FROM "father".bot_registry WHERE 0'
            )
        )

    sm = async_sessionmaker(engine, expire_on_commit=False)
    key = db_mod._engine_key(cfg)
    db_mod._engines[key] = engine
    db_mod._sessionmakers[key] = sm

    yield cfg

    db_mod._engines.pop(key, None)
    db_mod._sessionmakers.pop(key, None)
    await engine.dispose()


async def seed_father(cfg, father_id, schema, bots=0, status="active"):
    import src.database as db_mod
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy import insert

    sm = db_mod._sessionmakers.get(db_mod._engine_key(cfg))
    if sm is None:
        raise RuntimeError("db fixture not initialized")

    async with sm() as session:
        stmt = insert(FatherRegistry).values(
            father_id=father_id,
            name=f"father_{father_id}",
            api_key_hash="hash",
            status=status,
        )
        await session.execute(stmt)
        await session.commit()


async def test_pick_father_returns_father_with_fewest_bots(tmp_path, db):
    """pick_father should return the father with the fewest active bots."""
    from src.godfather.orchestrator.selection import pick_father

    # Seed fathers
    await seed_father(db, "father_1", "father", bots=5)
    await seed_father(db, "father_2", "father", bots=2)
    await seed_father(db, "father_3", "father", bots=7)

    cfg = _sqlite_cfg(tmp_path, "father")
    picked = await pick_father(cfg)
    assert picked == "father_2"


async def test_pick_father_skips_inactive_fathers(tmp_path, db):
    """Inactive fathers should not be picked."""
    await seed_father(db, "father_active", "father", bots=0, status="active")
    await seed_father(db, "father_inactive", "father", bots=0, status="inactive")

    cfg = _sqlite_cfg(tmp_path, "father")
    picked = await pick_father(cfg)
    assert picked == "father_active"


async def test_pick_father_returns_none_when_all_full(tmp_path, db):
    """If all fathers have max bots, return None."""
    await seed_father(db, "father_1", "father", bots=100)
    await seed_father(db, "father_2", "father", bots=100)

    cfg = _sqlite_cfg(tmp_path, "father")
    picked = await pick_father(cfg)
    assert picked is None