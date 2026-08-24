"""F6-8: end-to-end — dva fathera nad jednom bazom, limit prelaz, takeover."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from aiohttp import web
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from src.config import Config
from src.database import get_sessionmaker
from src.godfather import orchestrator as orch
from src.models.godfather import FatherRegistry
from tests.integration.conftest import SqliteDbCfg


def _cfg(path, schema):
    return SqliteDbCfg(
        host="", port=0, user="", password="", db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{path}",
    )


@pytest.fixture
def orch_env(app_db, monkeypatch):
    """Use app_db but create a separate database file for father2 and attach it."""
    cfg = _cfg(app_db.path, "father")
    app_db.register(cfg)

    db_path = app_db.path
    engine: AsyncEngine = app_db.engine

    # Create a separate database file for father2
    father2_db = Path(db_path).with_name("father2.db")

    # Create tables in father2 database
    engine2 = create_async_engine(f"sqlite+aiosqlite:///{father2_db}")
    async def _create_father2_tables():
        async with engine2.begin() as conn:
            # Create only the bot_registry table (no schema prefix in SQLite)
            await conn.exec_driver_sql('''
                CREATE TABLE IF NOT EXISTS bot_registry (
                    bot_id TEXT PRIMARY KEY,
                    token_encrypted TEXT NOT NULL,
                    owner_telegram_id INTEGER NOT NULL,
                    template TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    is_active INTEGER NOT NULL DEFAULT 1,
                    registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            await conn.commit()
    asyncio.run(_create_father2_tables())

    # Attach father2 database to main engine
    @event.listens_for(engine.sync_engine, "connect")
    def _attach_f2(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{father2_db}' AS father2")
        cur.close()

    # Also attach for the current connection
    async def _attach_now():
        async with engine.begin() as conn:
            await conn.exec_driver_sql(f"ATTACH DATABASE '{father2_db}' AS father2")
    asyncio.run(_attach_now())

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)

    yield cfg

    asyncio.run(engine2.dispose())


async def seed_father(cfg, fid, schema, status="active", port=0):
    sm = get_sessionmaker(cfg)
    async with sm() as s:
        s.add(FatherRegistry(
            father_id=fid, api_key_hash="", status=status,
            port=port or (8001 if schema == "father" else 8040),
            schema_name=schema,
        ))
        await s.commit()


@pytest.mark.asyncio
async def test_limit_overflow_routes_to_second_father(orch_env, tmp_path):
    cfg = orch_env
    from src.services.bot_publisher import create_bot

    await seed_father(cfg, "father1", "father")
    await seed_father(cfg, "father2", "father2")  # rezerva pod limitom

    conf = tmp_path / "conf"
    first = await create_bot(
        "bot-a", "123:AAA", 42, "frizer", "wsl", db_cfg=cfg, config_dir=conf,
    )
    print(f"First bot result: {first}")

    # Debug: check actual contents
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        father_bots = (await session.execute(text('SELECT bot_id FROM "father".bot_registry'))).scalars().all()
        father2_bots = (await session.execute(text('SELECT bot_id FROM "father2".bot_registry'))).scalars().all()
        print(f"father.bot_registry: {father_bots}")
        print(f"father2.bot_registry: {father2_bots}")

    second = await create_bot(
        "bot-b", "123:BBB", 42, "frizer", "wsl", db_cfg=cfg, config_dir=conf,
    )
    print(f"Second bot result: {second}")
    assert first["success"] and second["success"]

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        a = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father\".bot_registry WHERE bot_id = 'bot-a'"
        ))).scalar_one()
        b = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father2\".bot_registry WHERE bot_id = 'bot-b'"
        ))).scalar_one()
    assert (a, b) == (1, 1)


@pytest.mark.asyncio
async def test_takeover_end_to_end_via_http(orch_env, tmp_path, monkeypatch):
    """Mrtav father (niko ne sluša port) → 3 health iteracije → takeover na živog."""
    cfg = orch_env
    from aiohttp.test_utils import TestClient, TestServer

    happ = web.Application()
    happ.router.add_get("/health", lambda req: web.json_response({"status": "ok"}))
    client = TestClient(TestServer(happ))
    await client.start_server()
    live_url = str(client.make_url("/")).rstrip("/")
    live_port = live_url.rsplit(":", 1)[1]

    await seed_father(cfg, "father1", "father", port=8099)  # niko ne sluša
    await seed_father(cfg, "father2", "father2", port=int(live_port))

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        await s.execute(text(
            'INSERT INTO "father".bot_registry '
            "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
            "VALUES ('orphan-1', 'tok', 42, 'frizer', 'active', 1)"
        ))
        await s.commit()

    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "orphan-1.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n', encoding="utf-8"
    )

    original_ping = orch._ping

    async def smart_ping(url):
        return await original_ping(live_url if ":8040" in url else url)

    monkeypatch.setattr(orch, "_ping", smart_ping)
    async def mock_pick_father(db_cfg):
        return ("father2", live_url, "father2")
    monkeypatch.setattr(orch, "pick_father", mock_pick_father)
    try:
        for _ in range(3):
            flipped = await orch.check_all_fathers(cfg, config_dir=tmp_path / "conf")
    finally:
        await client.close()

    assert flipped == ["father1"]
    async with sm() as s:
        dead = (await s.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == "father1")
        )).scalar_one()
        assert dead.status == "dead"
        copied = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father2\".bot_registry WHERE bot_id = 'orphan-1'"
        ))).scalar_one()
    assert copied == 1

    import toml as toml_mod

    child = toml_mod.load(conf / "orphan-1.toml")
    assert child["father"]["api_url"].endswith(str(int(live_port)))
