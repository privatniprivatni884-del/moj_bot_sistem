"""F6-8: health tranzicije fail_count→dead i takeover flow."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest_asyncio
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src import database as db_mod
from src.godfather.orchestrator import health as health_mod
from src.godfather.orchestrator import lifecycle as lifecycle_mod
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
        url_override=f"sqlite+aiosqlite:///{tmp_path}/h.db",
    )


@pytest_asyncio.fixture
async def db(tmp_path, tmp_db_path):
    cfg = _cfg(tmp_path, "father")
    h_path = tmp_path / "h.db"
    father_path = tmp_path / "h_father.db"
    godfather_path = tmp_path / "h_godfather.db"
    engine = create_async_engine(tmp_db_path)

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        # Svaka šema = odvojen fajl: isti fajl pod više aliasa deli zaključavanje
        # pa mešoviti upiti u jednoj transakciji izazivaju "database is locked".
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
        cur.execute(f"ATTACH DATABASE '{h_path}' AS father2")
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


async def add_father(cfg, fid, schema, status="active", fails=0, port=0, restart_count=0, restart_window_start=None, last_restart_at=None):
    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        s.add(
            FatherRegistry(
                father_id=fid,
                api_key_hash="",
                status=status,
                fail_count=fails,
                port=port or 8001,
                schema_name=schema,
                managed_by="orchestrator",
                restart_count=restart_count,
                restart_window_start=restart_window_start,
                last_restart_at=last_restart_at,
            )
        )
        await s.commit()


async def test_father_health_transition_dead(tmp_path, db, monkeypatch):
    """fail_count >= 3 → status=dead + takeover."""

    fid = "father_test"
    await add_father(db, fid, "father", status="active", fails=2, port=8001)

    # Mock health check to fail
    with patch("src.godfather.orchestrator.health.check_father_health", new_callable=AsyncMock) as mock_health:
        mock_health.return_value = False
        await health_mod.increment_fail_count(db, fid)

    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        father = (await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == fid))).scalar_one()
        assert father.fail_count == 3
        assert father.status == "dead"

    # Takeover should succeed
    with patch("src.godfather.orchestrator.lifecycle.takeover", new_callable=AsyncMock) as mock_takeover:
        mock_takeover.return_value = True
        await lifecycle_mod.maybe_takeover(db, fid)

    async with sm() as s:
        father = (await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == fid))).scalar_one()
        assert father.status == "dead"


async def test_father_health_recovery(tmp_path, db):
    """fail_count < 3 → status stays active."""
    fid = "father_recovery"
    await add_father(db, fid, "father", status="active", fails=1, port=8001)

    await health_mod.increment_fail_count(db, fid)

    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        father = (await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == fid))).scalar_one()
        assert father.fail_count == 2
        assert father.status == "active"


async def test_takeover_creates_new_father(tmp_path, db, monkeypatch):
    """Takeover creates new father with same schema."""
    fid = "father_takeover"
    await add_father(db, fid, "father", status="dead", port=8001)

    with patch("src.godfather.orchestrator.lifecycle.takeover", new_callable=AsyncMock) as mock_takeover:
        mock_takeover.return_value = True
        await lifecycle_mod.maybe_takeover(db, fid)

    sm = db_mod.get_sessionmaker(db)
    async with sm() as s:
        from src.models.godfather import FatherRegistry
        new_father = (await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == fid))).scalar_one()
        assert new_father.status == "active"
        assert new_father.fail_count == 0
