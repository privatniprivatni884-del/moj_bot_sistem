"""F6-8: pick_father bira najmanje opterećenog aktivnog fathera pod limitom."""
from __future__ import annotations

from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src import database as db_mod
from src.config import DatabaseConfig
from src.godfather.orchestrator import pick_father
from src.models.base import Base
from src.models.godfather import FatherRegistry


class SqliteDbCfg(DatabaseConfig):
    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


def _sqlite_cfg(tmp_path: Path, schema: str) -> SqliteDbCfg:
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
    cfg = _sqlite_cfg(tmp_path, "father")
    db_path = tmp_path / "t.db"
    father_path = tmp_path / "t_father.db"
    godfather_path = tmp_path / "t_godfather.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        # Svaka šema = odvojen fajl: SQLite deli imenski prostor i zaključavanje
        # između aliasa istog fajla pa mešoviti upiti u jednoj transakciji
        # izazivaju "database is locked".
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
        cur.execute(f"ATTACH DATABASE '{db_path}' AS father2")
        cur.close()

    event.listen(engine.sync_engine, "connect", _attach)

    try:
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
        # father2 nema ORM metapodatke (BotRegistry je vezan na "father" šemu),
        # pa se prazna kopija bot_registry pravi CTAS-om radi COUNT(*) upita.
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
    finally:
        event.remove(engine.sync_engine, "connect", _attach)
        db_mod._engines.pop(key, None)
        db_mod._sessionmakers.pop(key, None)
        await engine.dispose()


async def seed_father(cfg, father_id, schema, bots=0, status="active"):
    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        s.add(
            FatherRegistry(
                father_id=father_id,
                api_key_hash="",
                status=status,
                port=8001 if schema == "father" else 8010,
                schema_name=schema,
            )
        )
        for i in range(bots):
            await s.execute(
                text(
                    f'INSERT INTO "{schema}".bot_registry '
                    "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
                    f"VALUES ('{father_id}-b{i}', 't', 1, '', 'active', 1)"
                )
            )
        await s.commit()


@pytest.mark.asyncio
async def test_picks_least_loaded_under_limit(db, monkeypatch):
    from src.config import Config

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 2
    monkeypatch.setattr("src.godfather.orchestrator._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=2)  # pun
    await seed_father(db, "father2", "father2", bots=0)  # prazan

    got = await pick_father(db)
    assert got == ("father2", "http://127.0.0.1:8010", "father2")


@pytest.mark.asyncio
async def test_returns_none_when_all_full(db, monkeypatch):
    from src.config import Config

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr("src.godfather.orchestrator._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=1)

    assert await pick_father(db) is None


@pytest.mark.asyncio
async def test_skips_dead_and_inactive(db, monkeypatch):
    from src.config import Config

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    monkeypatch.setattr("src.godfather.orchestrator._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=0, status="dead")

    assert await pick_father(db) is None
