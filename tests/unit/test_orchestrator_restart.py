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
async def restart_db(tmp_path):
    """DB with godfather config for restart testing."""
    import os
    os.environ["BOT_MASTER_KEY"] = "aa" * 32

    cfg = _cfg(tmp_path, "father")
    father_path = tmp_path / "father.db"
    godfather_path = tmp_path / "godfather.db"

    engine = db_mod.create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/restart.db")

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


@pytest.mark.asyncio
async def test_restart_policy_max_3_restarts_per_10min(restart_db, monkeypatch):
    """Restart policy: max 3 restarts per 10 minutes per managed father."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(lifecycle_mod, "_gf_cfg", lambda: fake)
    monkeypatch.setattr(health_mod, "takeover", AsyncMock(return_value={"moved": 0}))
    # `_simple_restart` na limitu zove `_mark_father_dead` → `takeover`, koji
    # namerno spawnuje zamenskog fathera; patch-ujemo i taj poziv da merimo
    # samo restart pokušaje.
    monkeypatch.setattr(lifecycle_mod, "takeover", AsyncMock(return_value={"moved": 0}))

    # Create a managed father that keeps failing
    await add_father(restart_db, "test-father-restart", "father", status="active", fails=3, restart_count=0)

    # Mock _ping to always fail
    async def unreachable(url, **kw):
        raise TimeoutError()

    monkeypatch.setattr(health_mod, "_ping", unreachable)

    # Mock spawn_father to always fail
    with patch("src.godfather.orchestrator.spawn_father", AsyncMock()) as mock_spawn:
        mock_spawn.side_effect = orch.OrchestratorError("fail")

        # First check_all_fathers should try restart (restart_count goes 0->1)
        flipped = await orch.check_all_fathers(restart_db)
        assert "test-father-restart" in flipped

        sm = db_mod.get_sessionmaker(restart_db)
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-restart")
            )).scalar_one()
            assert row.restart_count == 1
            assert row.restart_window_start is not None

        # Second check -> restart_count 2
        flipped = await orch.check_all_fathers(restart_db)
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-restart")
            )).scalar_one()
            assert row.restart_count == 2

        # Third check -> restart_count 3
        flipped = await orch.check_all_fathers(restart_db)
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-restart")
            )).scalar_one()
            assert row.restart_count == 3

        # Fourth check -> should NOT try restart (exceeded limit)
        flipped = await orch.check_all_fathers(restart_db)
        # Father should still be dead but no restart attempted
        # The mock should not have been called for the 4th time
        assert mock_spawn.call_count == 3


@pytest.mark.asyncio
async def test_restart_counter_resets_after_10min(restart_db, monkeypatch):
    """Restart counter resets after 10 minutes of no failures."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(lifecycle_mod, "_gf_cfg", lambda: fake)
    monkeypatch.setattr(health_mod, "takeover", AsyncMock(return_value={"moved": 0}))

    # Create a father with 3 restarts but window started > 10 min ago
    old_time = datetime.now(timezone.utc) - timedelta(minutes=15)
    await add_father(
        restart_db, "test-father-reset", "father",
        status="active", fails=3, restart_count=3,
        restart_window_start=old_time
    )

    async def unreachable(url, **kw):
        raise TimeoutError()

    monkeypatch.setattr(health_mod, "_ping", unreachable)

    with patch("src.godfather.orchestrator.spawn_father", AsyncMock()) as mock_spawn:
        mock_spawn.side_effect = orch.OrchestratorError("fail")

        # Should reset window and allow restart (restart_count goes 3->1 after reset)
        await orch.check_all_fathers(restart_db)

        sm = db_mod.get_sessionmaker(restart_db)
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-reset")
            )).scalar_one()
            # Window was reset, restart_count should be 1 (new attempt)
            assert row.restart_count == 1
            assert row.restart_window_start is not None
            # New window start should be recent (handle timezone)
            new_window = row.restart_window_start
            if new_window.tzinfo is None:
                new_window = new_window.replace(tzinfo=timezone.utc)
            assert new_window > old_time


@pytest.mark.asyncio
async def test_managed_father_restart_on_process_death(restart_db, monkeypatch):
    """When managed father process dies, orchestrator restarts it (up to limit)."""
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(lifecycle_mod, "_gf_cfg", lambda: fake)
    monkeypatch.setattr(health_mod, "takeover", AsyncMock(return_value={"moved": 0}))
    monkeypatch.setattr(lifecycle_mod, "takeover", AsyncMock(return_value={"moved": 0}))

    await add_father(restart_db, "test-father-death", "father", status="active", fails=0, restart_count=0)

    # Simulate continuous failures for restart attempts, then recovery
    ping_fail_count = 0

    async def fail_continuously(url, **kw):
        nonlocal ping_fail_count
        ping_fail_count += 1
        raise TimeoutError()

    monkeypatch.setattr(health_mod, "_ping", fail_continuously)

    with patch("src.godfather.orchestrator.spawn_father", AsyncMock()) as mock_spawn:
        mock_spawn.return_value = {"father_id": "test-father-death", "api_url": "http://test", "db_schema": "father"}

        # First check: fail_count=1, not dead yet
        flipped = await orch.check_all_fathers(restart_db)
        assert flipped == []
        assert mock_spawn.call_count == 0

        # Second check: fail_count=2, not dead yet
        flipped = await orch.check_all_fathers(restart_db)
        assert flipped == []
        assert mock_spawn.call_count == 0

        # Third check: fail_count=3, flips to dead, restart attempted
        flipped = await orch.check_all_fathers(restart_db)
        assert "test-father-death" in flipped
        assert mock_spawn.call_count == 1

        sm = db_mod.get_sessionmaker(restart_db)
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-death")
            )).scalar_one()
            assert row.restart_count == 1
            assert row.status == "dead"

        # Fourth check: father is dead, restart attempted again (persistent restart)
        flipped = await orch.check_all_fathers(restart_db)
        assert mock_spawn.call_count == 2
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-death")
            )).scalar_one()
            assert row.restart_count == 2

        # Fifth check: restart attempted again
        flipped = await orch.check_all_fathers(restart_db)
        assert mock_spawn.call_count == 3
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-death")
            )).scalar_one()
            assert row.restart_count == 3

        # Sixth check: restart limit reached (3/10min), no more attempts
        flipped = await orch.check_all_fathers(restart_db)
        assert mock_spawn.call_count == 3  # No additional spawn call
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-death")
            )).scalar_one()
            assert row.restart_count == 3

        # Now simulate recovery - ping succeeds
        async def ping_succeeds(url, **kw):
            return True

        monkeypatch.setattr(health_mod, "_ping", ping_succeeds)

        # Seventh check: ping succeeds, fail_count resets, status becomes active
        flipped = await orch.check_all_fathers(restart_db)
        async with sm() as s:
            row = (await s.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == "test-father-death")
            )).scalar_one()
            assert row.fail_count == 0
            assert row.status == "active"
            # restart_count stays at 3 until window expires

