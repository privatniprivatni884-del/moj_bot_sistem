"""F6-8: Restart policy for managed fathers (max 3 restarts per 10 minutes)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from sqlalchemy import select

from src import database as db_mod
from src.config import Config
from src.godfather import orchestrator as orch
from src.godfather.orchestrator import health as health_mod
from src.godfather.orchestrator import lifecycle as lifecycle_mod
from src.models.godfather import FatherRegistry
from tests.helpers import SqliteDbCfg


def _cfg(tmp_path, schema: str) -> SqliteDbCfg:
    return SqliteDbCfg(
        host="",
        port=0,
        user="",
        password="",
        database="",
        db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{tmp_path}/restart.db",
    )


@pytest_asyncio.fixture
async def restart_db(tmp_path, tmp_db_path):
    """DB with godfather config for restart testing."""
    import os
    os.environ["BOT_MASTER_KEY"] = "aa" * 32

    cfg = _cfg(tmp_path, "father")
    father_path = tmp_path / "father.db"
    godfather_path = tmp_path / "godfather.db"

    engine = db_mod.create_async_engine(tmp_db_path)

    from sqlalchemy import event

    from src.models.base import Base

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{father_path}' AS father")
        cur.execute(f"ATTACH DATABASE '{godfather_path}' AS godfather")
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

    sm = db_mod.async_sessionmaker(engine, expire_on_commit=False)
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


async def test_restart_policy_respects_max_attempts(tmp_path, restart_db):
    """F6-8: After 3 restarts in 10min, father should be marked 'dead' (status='dead')."""
    import src.godfather.orchestrator.lifecycle as lifecycle_mod
    from unittest.mock import AsyncMock

    cfg = restart_db
    fid = "father_restart_test"

    await add_father(cfg, fid, "father", status="active", port=8001)

    # Mock the health check to return unhealthy
    with patch("src.godfather.orchestrator.health.check_father_health", new_callable=AsyncMock) as mock_health:
        mock_health.return_value = False

        # Trigger restart loop 4 times (3 allowed + 1 over limit)
        for i in range(4):
            await lifecycle_mod.maybe_restart_father(cfg, fid)
            await asyncio.sleep(0.01)

    # Check that father is marked dead after 3 restarts
    sm = db_mod.get_sessionmaker(cfg)
    async with sm() as s:
        from sqlalchemy import select
        from src.models.godfather import FatherRegistry
        father = (await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == fid))).scalar_one()
        assert father.status == "dead"
        assert father.restart_count == 3


async def test_restart_window_reset(tmp_path, restart_db):
    """After 10 minutes, restart counter should reset."""
    import src.godfather.orchestrator.lifecycle as lifecycle_mod
    from unittest.mock import AsyncMock
    import time

    cfg = restart_db
    fid = "father_window_test"

    await add_father(cfg, fid, "father", status="active", port=8002)

    with patch("src.godfather.orchestrator.health.check_father_health", new_callable=AsyncMock) as mock_health:
        mock_health.return_value = False

        # 2 restarts
        await lifecycle_mod.maybe_restart_father(cfg, fid)
        await asyncio.sleep(0.01)
        await lifecycle_mod.maybe_restart_father(cfg, fid)
        await asyncio.sleep(0.01)

        sm = db_mod.get_sessionmaker(restart_db)
        async with sm() as s:
            from sqlalchemy import select
            from src.models.godfather import FatherRegistry
            father = (await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == fid))).scalar_one()
            assert father.restart_count == 2

        # Manually adjust restart_window_start to be > 10 min ago (simulate time passing)
        sm = db_mod.get_sessionmaker(restart_db)
        async with sm() as s:
            from sqlalchemy import update
            from datetime import datetime, timedelta, timezone
            await s.execute(
                update(FatherRegistry)
                .where(FatherRegistry.father_id == fid)
                .values(restart_window_start=datetime.now(timezone.utc) - timedelta(minutes=15))
            )
            await s.commit()

        # Now restart again - should reset counter
        await lifecycle_mod.maybe_restart_father(cfg, fid)
        await asyncio.sleep(0.01)

        sm = db_mod.get_sessionmaker(restart_db)
        async with sm() as s:
            from sqlalchemy import select
            from src.models.godfather import FatherRegistry
            father = (await s.execute(select(FatherRegistry).where(FatherRegistry.father_id == fid))).scalar_one()
            assert father.restart_count == 1  # Counter reset