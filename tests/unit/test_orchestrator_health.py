"""F6-8: health tranzicije fail_count→dead i takeover flow."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
import toml as toml_mod
from sqlalchemy import event, select, text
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
        url_override=f"sqlite+aiosqlite:///{tmp_path}/h.db",
    )


@pytest_asyncio.fixture
async def db(tmp_path):
    cfg = _cfg(tmp_path, "father")
    h_path = tmp_path / "h.db"
    father_path = tmp_path / "h_father.db"
    godfather_path = tmp_path / "h_godfather.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{h_path}")

    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        # Svaka šema = odvojen fajl: isti fajl pod više aliasa deli zaključavanje
        # pa mešoviti upiti u jednoj transakciji izazivaju "database is locked".
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
        cur.execute(f"ATTACH DATABASE '{h_path}' AS father2")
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
            # father2 nema ORM metapodatke (BotRegistry vezan na "father"), pa se
            # prazna kopija bot_registry pravi CTAS-om radi COUNT(*) upita.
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


async def add_father(cfg, fid, schema, status="active", fails=0, port=0):
    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        s.add(
            FatherRegistry(
                father_id=fid,
                api_key_hash="",
                status=status,
                fail_count=fails,
                port=port or (8001 if schema == "father" else 8020),
                schema_name=schema,
            )
        )
        await s.commit()


async def add_bot_real(cfg_same_file, schema, bot_id):
    """Upis u proizvoljnu father šemu kroz raw SQL (ORM model je fiksan)."""
    sm = db_mod.get_sessionmaker(cfg_same_file)
    async with sm() as s:
        await s.execute(
            text(
                f'INSERT INTO "{schema}".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
                f"VALUES ('{bot_id}', 'tok', 42, 'frizer', 'active', 1)"
            )
        )
        await s.commit()


@pytest.mark.asyncio
async def test_fail_count_accumulates_then_dead(db, monkeypatch):
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)
    # takeover se ne testira ovde — spreči pravi spawn kad father padne:
    monkeypatch.setattr(orch, "takeover", AsyncMock(return_value={"moved": 0}))

    async def unreachable(url, **kw):
        raise TimeoutError()

    monkeypatch.setattr(orch, "_ping", unreachable)
    await add_father(db, "father1", "father", fails=2)

    flipped = await orch.check_all_fathers(db)
    assert flipped == ["father1"]

    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        row = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "father1")
            )
        ).scalar_one()
        assert row.status == "dead"
        assert row.fail_count == 3


@pytest.mark.asyncio
async def test_success_resets_fail_count(db, monkeypatch):
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)

    async def healthy(url, **kw):
        return True

    monkeypatch.setattr(orch, "_ping", healthy)
    await add_father(db, "father1", "father", fails=2)

    flipped = await orch.check_all_fathers(db)
    assert flipped == []
    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        row = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "father1")
            )
        ).scalar_one()
        assert row.fail_count == 0
        assert row.status == "active"


@pytest.mark.asyncio
async def test_takeover_moves_rows_and_updates_toml(db, tmp_path, monkeypatch):
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)

    await add_father(db, "father1", "father", status="dead")
    await add_father(db, "father2", "father2", port=8020)
    await add_bot_real(db, "father", "frizer-01")

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "frizer-01.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n',
        encoding="utf-8",
    )

    result = await orch.takeover(db, "father1", config_dir=cfg_dir)
    assert result["target"] == "father2"

    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        copied = (
            await s.execute(text('SELECT bot_id FROM "father2".bot_registry'))
        ).scalars().all()
        assert copied == ["frizer-01"]
        old_cnt = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "father1")
            )
        ).scalar_one()
        new_cnt = (
            await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "father2")
            )
        ).scalar_one()
        assert old_cnt.child_bot_count == 0
        assert new_cnt.child_bot_count == 1

    child = toml_mod.load(cfg_dir / "frizer-01.toml")
    assert child["father"]["api_url"] == "http://127.0.0.1:8020"
