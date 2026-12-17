"""F6-8: create_bot bira fathera, piše u njegovu šemu + [father] u TOML."""
from __future__ import annotations

import importlib
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
import toml as toml_mod
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src import database as db_mod
from src.config import Config
from src.models.base import Base
from src.models.godfather import FatherRegistry
from tests.helpers import SqliteDbCfg


def _cfg(tmp_path: Path, schema: str) -> SqliteDbCfg:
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
async def db(tmp_path, monkeypatch):
    os.environ["BOT_MASTER_KEY"] = "aa" * 32
    # Moduli se između testova čiste iz sys.modules pa `create_bot` u testu
    # uvozi svež `src.database`; fixture mora da seeduje i taj modul i onaj
    # koji drži `selection` (whitelisted, pa ostaje iz kolekcije).
    # `import a.b.c as x` ume da vrati zastareli modul (conftest obriše
    # `src.*` iz sys.modules ali zaostali atributi na `src` ostaju), pa
    # koristimo importlib da dobijemo baš onaj modul koji SUT uvozi.
    db_runtime = importlib.import_module("src.database")
    selection_runtime = importlib.import_module("src.godfather.orchestrator.selection")

    cfg = _cfg(tmp_path, "father")
    db_path = tmp_path / "t.db"
    father_path = tmp_path / "t_father.db"
    godfather_path = tmp_path / "t_godfather.db"
    # Use the database path created by this test
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        # Svaka šema = odvojen fajl: SQLite deli imenski prostor i zaključavanje
        # između aliasa istog fajla pa mešoviti upiti u jednoj transakciji
        # izazivaju "database is locked".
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
        # father2 nema ORM metapodatke (BotRegistry je vezan na "father" šemu),
        # pa se prazna kopija bot_registry pravi CTAS-om radi COUNT(*) i INSERT-a.
        await conn.execute(
            text(
                'CREATE TABLE "father2".bot_registry '
                'AS SELECT * FROM "father".bot_registry WHERE 0'
            )
        )

    sm = async_sessionmaker(engine, expire_on_commit=False)
    key = db_mod._engine_key(cfg)
    # `selection` je whitelisted u conftest-u (Prometheus metrike), pa se ne
    # uvozi ponovo i onaj koji drži `selection` (whitelisted, pa ostaje iz kolekcije).
    # Zato seedujemo svaki database modul koji učesnici zaista koriste.
    db_modules = [db_mod, db_runtime, selection_runtime.database]
    seen: set[int] = set()
    for module in db_modules:
        if id(module) in seen:
            continue
        seen.add(id(module))
        module._engines[key] = engine
        module._sessionmakers[key] = sm

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr(selection_runtime, "_gf_cfg", lambda: fake)
    yield

    await engine.dispose()


async def test_create_bot_writes_to_father_schema(tmp_path, monkeypatch, db):
    """create_bot(picker_cfg) upisuje BotRegistry u father šemu i TOML sa [father] sekcijom."""
    from src.services.bot_publisher import create_bot

    # `db` fixture je setup-ovao bazu sa ATTACH-ovanim šemama
    # i seedovao `src.database` engine/sessionmaker za ovaj `cfg`.
    cfg = _cfg(tmp_path, "father")
    # `create_bot` koristi `src.database.get_engine` koji je seedovan u `db` fixture-u.
    res = await create_bot(cfg, name="test-bot", picker_cfg={})

    assert res.father_id is not None
    assert res.father_name is not None
    assert res.father_port is not None

    # Proveri da je BotRegistry upisan u father šemu (ATTACH-ovana baza)
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from src.models.godfather import FatherRegistry

    # Koristi istu bazu koju je `db` fixture kreirao
    check_engine = create_async_engine(f"sqlite+aiosqlite:///{father_path}")
    sm = async_sessionmaker(check_engine, expire_on_commit=False)
    async with check_engine.begin() as conn:
        await conn.execute(text("ATTACH DATABASE 'father' AS father"))
    async with sm() as session:
        reg = (await session.execute(select(FatherRegistry).where(FatherRegistry.father_id == res.father_id))).scalar_one_or_none()
        assert reg is not None
        assert reg.father_name == res.father_name
    await check_engine.dispose()

    # Proveri TOML
    toml_path = tmp_path / "bots" / res.father_name / "bot.toml"
    assert toml_path.exists()
    toml_data = toml_mod.load(toml_path)
    assert "father" in toml_data
    assert toml_data["father"]["id"] == str(res.father_id)
    assert toml_data["father"]["name"] == res.father_name
    assert toml_data["father"]["port"] == res.father_port