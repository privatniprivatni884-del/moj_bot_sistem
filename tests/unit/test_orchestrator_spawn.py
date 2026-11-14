"""F6-8: spawn_father — subprocess + health wait + cleanup pri neuspehu."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.godfather import orchestrator as orch
from src.godfather.orchestrator import selection as selection_mod
from src.godfather.orchestrator import spawn as spawn_mod


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig
    return DatabaseConfig(
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test",
        db_schema="godfather",
    )


def _proc_mock(alive: bool):
    p = MagicMock()
    p.returncode = None if alive else 1
    p.terminate = MagicMock()
    p.kill = MagicMock()
    p.wait = AsyncMock(return_value=0)
    return p


@pytest.mark.asyncio
async def test_spawn_success_sets_active(db_cfg, monkeypatch):
    proc = _proc_mock(alive=True)
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_ok(url, **kw):
        return True

    monkeypatch.setattr("src.godfather.orchestrator.spawn._wait_healthy", fake_health_ok)
    monkeypatch.setattr(selection_mod, "_free_port", lambda start=8001: 8077)

    # Use unique IDs to avoid conflicts
    got = await orch.spawn_father(db_cfg, "test_father_success_1", "test_schema_success_1")
    assert got["api_url"] == "http://127.0.0.1:8077"
    assert got["db_schema"].startswith("father")
    proc.terminate.assert_not_called()


@pytest.mark.asyncio
async def test_spawn_failure_cleans_up(db_cfg, monkeypatch):
    """spawn_father cleans up process when health check fails."""
    proc = _proc_mock(alive=True)
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_no(url, **kw):
        return False

    monkeypatch.setattr("src.godfather.orchestrator.spawn._wait_healthy", fake_health_no)
    monkeypatch.setattr(selection_mod, "_free_port", lambda start=8001: 8078)

    # Use unique IDs to avoid conflicts with existing data
    with pytest.raises(orch.OrchestratorError):
        await orch.spawn_father(db_cfg, "test_fail_father_1", "test_fail_schema_1")

    # Process should be terminated when health check fails
    proc.terminate.assert_called_once()


def test_free_port_skips_busy(monkeypatch):
    real_bind = __import__("socket").socket.bind

    busy = {8010}

    def fake_bind(self, addr):
        if addr[1] in busy:
            raise OSError("busy")
        return real_bind(self, addr)

    monkeypatch.setattr("socket.socket.bind", fake_bind)
    assert orch._free_port(start=8010) == 8011


def test_spawn_constants():
    assert orch.HEALTH_INTERVAL_S == 30
    assert orch.SPAWN_HEALTH_WAIT_S == 15


@pytest.mark.asyncio
async def test_spawn_failure_dead_process_no_terminate(db_cfg, monkeypatch):
    proc = _proc_mock(alive=False)  # proces već mrtav — terminate se ne zove
    monkeypatch.setattr(
        asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_no(url, **kw):
        return False

    monkeypatch.setattr(spawn_mod, "_wait_healthy", fake_health_no)
    monkeypatch.setattr(selection_mod, "_free_port", lambda start=8001: 8079)
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    session.delete = AsyncMock()
    r_count, r_exists, r_stale = MagicMock(), MagicMock(), MagicMock()
    r_count.scalar_one.return_value = 0
    r_exists.scalar_one_or_none.return_value = None
    r_stale.scalar_one_or_none.return_value = MagicMock()
    session.execute = AsyncMock(side_effect=[r_count, r_exists, r_stale])
    ctx.__aenter__.return_value = session
    monkeypatch.setattr("src.database.get_sessionmaker", lambda cfg: sm)

    with pytest.raises(orch.OrchestratorError):
        await orch.spawn_father(db_cfg, "father1", "father")
    proc.terminate.assert_not_called()


# --- DGR: zaštita registry-ja pri restartu managed father-a -----------------


async def _sqlite_sessionmaker():
    """Sessionmaker nad privremenom SQLite bazom (šema `godfather` -> None)."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.godfather import FatherRegistry

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        execution_options={"schema_translate_map": {"godfather": None}},
    )
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: FatherRegistry.__table__.create(c))
    return async_sessionmaker(engine), FatherRegistry


@pytest.mark.asyncio
async def test_restart_of_known_father_is_allowed(db_cfg, monkeypatch):
    """Restart managed father-a ne sme da padne na sopstvenom registry redu."""
    sm, registry = await _sqlite_sessionmaker()
    async with sm() as session:
        async with session.begin():
            session.add(
                registry(
                    father_id="father_known",
                    schema_name="schema_known",
                    name="",
                    port=8099,
                )
            )

    monkeypatch.setattr(spawn_mod, "get_sessionmaker", lambda cfg: sm)
    proc = _proc_mock(alive=True)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=proc))
    monkeypatch.setattr(spawn_mod, "_wait_healthy", AsyncMock(return_value=True))
    monkeypatch.setattr(selection_mod, "_free_port", lambda start=8001: 8079)

    got = await spawn_mod.spawn_father(db_cfg, "father_known", "schema_known")

    assert got["father_id"] == "father_known"
    assert got["db_schema"] == "schema_known"


@pytest.mark.asyncio
async def test_conflicting_schema_of_other_father_is_rejected(db_cfg, monkeypatch):
    """Tuđi father koji već koristi istu šemu mora da bude odbijen."""
    sm, registry = await _sqlite_sessionmaker()
    async with sm() as session:
        async with session.begin():
            session.add(
                registry(
                    father_id="father_other",
                    schema_name="taken_schema",
                    name="",
                    port=8098,
                )
            )

    monkeypatch.setattr(spawn_mod, "get_sessionmaker", lambda cfg: sm)

    with pytest.raises(orch.OrchestratorError):
        await spawn_mod.spawn_father(db_cfg, "father_new", "taken_schema")


@pytest.mark.asyncio
async def test_reserve_father_id_retries_on_unique_conflict(db_cfg, monkeypatch):
    """Sudar na UNIQUE(father_id) mora da se prevede u OrchestratorError, ne IntegrityError."""
    sm, registry = await _sqlite_sessionmaker()
    async with sm() as session:
        async with session.begin():
            session.add(
                registry(
                    father_id="father_collide",
                    schema_name="schema_collide",
                    name="",
                )
            )

    class _EmptyResult:
        def first(self):
            return None

    class _RaceSession:
        """Sesija koja simulira race: SELECT ne vidi red, a INSERT ga duplira."""

        def __init__(self, inner):
            self._inner = inner

        async def __aenter__(self):
            await self._inner.__aenter__()
            return self

        async def __aexit__(self, *exc):
            return await self._inner.__aexit__(*exc)

        def begin(self):
            return self._inner.begin()

        async def execute(self, stmt, *args, **kwargs):
            if getattr(stmt, "is_select", False):
                return _EmptyResult()
            return await self._inner.execute(stmt, *args, **kwargs)

        def add(self, obj):
            obj.father_id = "father_collide"
            return self._inner.add(obj)

    class _RaceSessionmaker:
        def __call__(self):
            return _RaceSession(sm())

    monkeypatch.setattr(spawn_mod, "get_sessionmaker", lambda cfg: _RaceSessionmaker())

    with pytest.raises(orch.OrchestratorError):
        await spawn_mod._reserve_father_id(db_cfg)
