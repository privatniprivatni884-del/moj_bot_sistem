"""F6-8: create_bot bira fathera, piše u njegovu šemu + [father] u TOML."""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
import toml as toml_mod
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src import database as db_mod
from src.config import Config, DatabaseConfig
from src.godfather import orchestrator as orch
from src.models.base import Base
from src.models.godfather import FatherRegistry


class SqliteDbCfg(DatabaseConfig):
    url_override: str = ""

    @property
    def url(self) -> str:
        return self.url_override or super().url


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
    cfg = _cfg(tmp_path, "father")
    db_path = tmp_path / "t.db"
    father_path = tmp_path / "t_father.db"
    godfather_path = tmp_path / "t_godfather.db"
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
    db_mod._engines[key] = engine
    db_mod._sessionmakers[key] = sm

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)
    yield cfg, tmp_path

    db_mod._engines.pop(key, None)
    db_mod._sessionmakers.pop(key, None)
    await engine.dispose()


async def seed(cfg, fid, schema, bots=0, port=0):
    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        s.add(
            FatherRegistry(
                father_id=fid,
                api_key_hash="",
                status="active",
                port=port or (8001 if schema == "father" else 8030),
                schema_name=schema,
            )
        )
        for i in range(bots):
            await s.execute(
                text(
                    f'INSERT INTO "{schema}".bot_registry '
                    "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
                    f"VALUES ('full-{i}', 't', 1, '', 'active', 1)"
                )
            )
        await s.commit()


@pytest.mark.asyncio
async def test_create_bot_writes_to_chosen_father(db, monkeypatch):
    from src.services.bot_publisher import create_bot

    monkeypatch.setattr(orch, "spawn_father", AsyncMock())  # nikad realan subprocess

    cfg, tmp_path = db
    await seed(cfg, "father1", "father", bots=0)

    got = await create_bot(
        "novi-bot", "123:ABC", 42, "frizer", "wsl",
        db_cfg=cfg, config_dir=tmp_path / "conf",
    )
    assert got["success"] is True

    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        row = (
            await s.execute(
                text("SELECT bot_id FROM \"father\".bot_registry WHERE bot_id = 'novi-bot'")
            )
        ).scalar_one_or_none()
        assert row == "novi-bot"

    child = toml_mod.load(tmp_path / "conf" / "novi-bot.toml")
    assert child["father"]["api_url"] == "http://127.0.0.1:8001"


@pytest.mark.asyncio
async def test_create_bot_spawns_when_full(db, monkeypatch):
    from src.services.bot_publisher import create_bot

    monkeypatch.setattr(orch, "spawn_father", AsyncMock())  # nikad realan subprocess

    cfg, tmp_path = db
    await seed(cfg, "father1", "father", bots=1)  # limit=1 → pun
    await seed(cfg, "father2", "father2")  # rezervni pod limitom

    got = await create_bot(
        "bot-2", "123:ABC", 42, "frizer", "wsl",
        db_cfg=cfg, config_dir=tmp_path / "conf",
    )
    assert got["success"] is True

    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        row = (
            await s.execute(
                text("SELECT bot_id FROM \"father2\".bot_registry WHERE bot_id = 'bot-2'")
            )
        ).scalar_one_or_none()
        assert row == "bot-2"
    child = toml_mod.load(tmp_path / "conf" / "bot-2.toml")
    assert child["father"]["api_url"] == "http://127.0.0.1:8030"


@pytest.mark.asyncio
async def test_create_bot_errors_when_no_father_possible(db, monkeypatch):
    from src.services.bot_publisher import create_bot

    cfg, tmp_path = db
    await seed(cfg, "father1", "father", bots=1)  # pun, nema drugog
    monkeypatch.setattr(
        orch,
        "spawn_father",
        AsyncMock(side_effect=orch.OrchestratorError("ne može")),
    )

    got = await create_bot(
        "bot-x", "123:ABC", 42, "frizer", "wsl",
        db_cfg=cfg, config_dir=tmp_path / "conf",
    )
    assert got["success"] is False
    assert got["code"] == 503
